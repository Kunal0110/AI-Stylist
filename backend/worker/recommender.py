"""
Sprint 8: Recommendation Engine

Finds visually similar products using pgvector cosine distance,
reranks results by return policy confidence, and generates
structured explainability reasons.
"""

import logging
import os
import re
import json
from typing import Optional, Any
from dataclasses import dataclass, field
import concurrent.futures
import requests
import io
import base64
from PIL import Image
import google.generativeai as genai

from worker.fit_reliability import geometry_similarity
from worker.gender_inference import infer_gender
from worker.category_taxonomy import canonicalize_category, infer_category, is_family_category, family_children, category_exclusion

from langgraph.graph import StateGraph, END
from typing import TypedDict, List, Dict, Any

class RecommenderState(TypedDict):
    wardrobe_item_id: str
    limit: int
    filters: Any
    source: Dict
    tgt_categories: List[str]
    search_iteration: int
    shortlist_budget: int
    
    candidates: List[Dict]
    enriched: List[Dict]
    ranked: List[Dict]
    results: List[Any]
    error: str

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 512
DEFAULT_LIMIT = 10
N_CANDIDATES = 50      # Fetch this many from vector search, rerank down to `limit`


# ─── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class ReasonItem:
    """Single explanation reason: {type, evidence}"""
    type: str    # visual_similarity | category_match | color_match | return_policy | size_confidence | geometry_fit | style_alignment
    evidence: str

    def to_dict(self) -> dict:
        return {"type": self.type, "evidence": self.evidence}


@dataclass
class RecommendationResult:
    product_id: str
    source_id: str
    name: str
    brand: str
    category: str
    gender: Optional[str]
    color: Optional[str]
    price: Optional[float]
    image_url: Optional[str]
    similarity_score: float        # 0-1 cosine similarity
    rerank_score: float            # final score after boosting
    source_type: str = "catalog"   # catalog | live_web
    buy_url: Optional[str] = None
    fit_note: Optional[str] = None
    # Style tags
    style_tags: list[str] = field(default_factory=list)
    fabric_tags: list[str] = field(default_factory=list)
    occasion_tags: list[str] = field(default_factory=list)
    color_theory_tags: list[str] = field(default_factory=list)
    # Rich metadata
    return_summary: Optional[dict] = None
    review_summary: Optional[dict] = None
    confidence_summary: Optional[dict] = None
    availability_summary: Optional[dict] = None
    price_change_summary: Optional[dict] = None
    provenance_summary: Optional[dict] = None
    variant_size_matrix: list[dict] = field(default_factory=list)
    primary_image_url: Optional[str] = None
    size_recommendation: Optional[dict] = None
    size_recommendation_by_brand_chart: Optional[dict] = None
    score_breakdown: Optional[dict] = None
    # LLM / explanability
    stylist_explanation: Optional[str] = None
    confidence_dimensions: dict[str, Any] = field(default_factory=dict)
    compatibility: dict[str, Any] = field(default_factory=dict)
    reasons: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict:
        def _safe_reason(r):
            if isinstance(r, dict):
                return r
            if hasattr(r, "to_dict"):
                return r.to_dict()
            return str(r)

        return {
            "product_id": self.product_id,
            "source_id": self.source_id,
            "name": self.name,
            "brand": self.brand,
            "category": self.category,
            "gender": self.gender,
            "color": self.color,
            "price": self.price,
            "image_url": self.image_url,
            "primary_image_url": self.primary_image_url,
            "similarity_score": round(self.similarity_score, 4),
            "rerank_score": round(self.rerank_score, 4),
            "source_type": self.source_type,
            "buy_url": self.buy_url,
            "fit_note": self.fit_note,
            "style_tags": self.style_tags,
            "fabric_tags": self.fabric_tags,
            "occasion_tags": self.occasion_tags,
            "color_theory_tags": self.color_theory_tags,
            "return_summary": self.return_summary,
            "review_summary": self.review_summary,
            "confidence_summary": self.confidence_summary,
            "availability_summary": self.availability_summary,
            "price_change_summary": self.price_change_summary,
            "provenance_summary": self.provenance_summary,
            "variant_size_matrix": self.variant_size_matrix,
            "size_recommendation": self.size_recommendation,
            "size_recommendation_by_brand_chart": self.size_recommendation_by_brand_chart,
            "score_breakdown": self.score_breakdown,
            "stylist_explanation": self.stylist_explanation,
            "confidence_dimensions": self.confidence_dimensions,
            "compatibility": self.compatibility,
            "reasons": [_safe_reason(r) for r in self.reasons],
        }


@dataclass
class SimilarityFilters:
    color: Optional[str] = None
    max_price: Optional[float] = None
    fit_type: Optional[str] = None
    category: Optional[str] = None
    use_live_web: bool = True
    user_gender: Optional[str] = None
    intent_query: Optional[str] = None
    occasion: Optional[str] = None
    strict_gender: bool = False
    strict_category: bool = False
    compatibility_mode: bool = False
    style_goal: Optional[str] = None
    allowed_categories: list[str] = field(default_factory=list)
    strategy_mode: Optional[str] = None


# ─── Recommender ─────────────────────────────────────────────────────────────

class Recommender:
    """
    pgvector-powered product recommender with reranking and explainability.
    """

    def __init__(self, supabase, user_id: Optional[str] = None):
        self.supabase = supabase
        self.user_id = user_id
        self.live_enabled = os.getenv("LIVE_WEB_RETRIEVAL_ENABLED", "true").lower() == "true"
        self._last_trace: dict[str, Any] = {}
        self._color_harmony_cache: dict[str, dict[str, Any]] = {}
        self._color_harmony_llm_enabled = os.getenv("RECOMMENDER_COLOR_LLM_ENABLED", "true").lower() == "true"
        self._color_harmony_model = os.getenv("RECOMMENDER_COLOR_LLM_MODEL", "gemini-2.5-flash")
        self._color_client = None

    def _dim_score(self, value: Any) -> float:
        if isinstance(value, dict):
            value = value.get("score")
        try:
            return max(0.0, min(1.0, float(value or 0.0)))
        except Exception:
            return 0.0

    def get_last_trace(self) -> dict[str, Any]:
        """Return the debug/observability trace dict from the most recent find_similar() call."""
        return self._last_trace or {}

    def _allowed_gender_scope(self, filters: SimilarityFilters) -> list[str]:
        user_gender = str(filters.user_gender or "").strip().lower()
        if user_gender in {"male", "female"}:
            return [user_gender, "unisex"]
        if user_gender == "unisex":
            return ["unisex"]
        return []


    def _node_style_analyst(self, state: RecommenderState) -> RecommenderState:
        wardrobe_item_id = state["wardrobe_item_id"]
        source = self._get_wardrobe_item(wardrobe_item_id)
        if not source:
            import logging
            logging.getLogger(__name__).warning(f"Wardrobe item {wardrobe_item_id} not found.")
            state["error"] = "not_found"
            return state
        state["source"] = source

        filters = state["filters"]
        if filters.category:
            from worker.category_taxonomy import canonicalize_category
            tgt_categories = [canonicalize_category(filters.category) or str(filters.category).strip().lower()]
        else:
            strategy_ctx = self._source_strategy_context(source)
            preferred = strategy_ctx.get("structured_strategy", {}).get("preferred_target_categories", [])
            if preferred:
                from worker.category_taxonomy import canonicalize_category
                tgt_categories = [canonicalize_category(c) or str(c).strip().lower() for c in preferred[:4] if str(c).strip()]
            else:
                src_category = (source.get("category") or "piece").replace("_", " ")
                from worker.garment_analyzer import get_compatibility_tree
                from worker.category_taxonomy import canonicalize_category
                options = get_compatibility_tree().get(src_category, [])
                tgt_categories = [canonicalize_category(c) or str(c).strip().lower() for c in (options[:3] if options else ["pants", "jeans"])]

        deduped = []
        for cat in tgt_categories:
            if cat and cat not in deduped: deduped.append(cat)
        
        state["tgt_categories"] = deduped
        filters.allowed_categories = list(deduped)
        if not filters.strategy_mode:
            filters.strategy_mode = "prompt_refined_mode" if filters.category else "default_strategy_mode"
        try:
            self._last_trace["target_categories"] = list(deduped)
            self._last_trace["strategy_mode"] = filters.strategy_mode
        except Exception:
            pass
        state["filters"] = filters
        return state

    def _node_catalog_search(self, state: RecommenderState) -> RecommenderState:
        iteration = state.get("search_iteration", 0)
        filters = state["filters"]
        source = state.get("source")
        tgt_categories = state.get("tgt_categories", [])
        
        if iteration > 0:
            if hasattr(filters, 'max_price') and filters.max_price:
                filters.max_price = filters.max_price * 1.5
            
        shortlist_budget = state.get("shortlist_budget", 50)
        per_cat_limit = max(1, shortlist_budget // len(tgt_categories)) if tgt_categories else shortlist_budget
        remainder = max(0, shortlist_budget - (per_cat_limit * len(tgt_categories)))
        candidates = []
        
        for idx, cat in enumerate(tgt_categories):
            cat_limit = per_cat_limit + (1 if idx < remainder else 0)
            db_candidates = self._vector_search(source, filters, cat_limit, override_category=cat)
            candidates.extend(db_candidates)
            
        if filters.compatibility_mode and len(candidates) > shortlist_budget:
            candidates = candidates[:shortlist_budget]
            
        state["candidates"] = candidates
        state["search_iteration"] = iteration + 1
        try:
            self._last_trace["counts"]["retrieved"] = len(candidates)
        except Exception:
            pass
        return state
        
    def _node_fit_validation(self, state: RecommenderState) -> RecommenderState:
        candidates = state.get("candidates", [])
        source = state.get("source", {})
        filters = state["filters"]
        
        if not candidates:
            state["enriched"] = []
            return state
            
        candidate_ids = [c["product_id"] for c in candidates if c.get("product_id")]
        enriched = self._enrich_candidates(candidates, candidate_ids, source)
        
        if getattr(filters, 'use_live_web', False) and getattr(self, 'live_enabled', False) and len(enriched) < max(6, state["limit"]):
            enriched.extend(self._live_expand(source, filters, limit=max(state["limit"], 8)))
            
        enriched = self._apply_hard_filters(enriched, source, filters)
        
        if not enriched:
            state["enriched"] = []
            return state
            
        for c in enriched:
            sim = c.get("similarity", 0.0)
            return_summary = c.get("return_summary") or {}
            reliability = c.get("measurement_reliability") or 0.5
            brand_fit_score = c.get("brand_fit_score") or 0.6
            geometry_sim = c.get("geometry_similarity")

            return_days = return_summary.get("return_window_days", 0) or 0
            return_boost = min(return_days / 200.0, 0.15)
            reliability_boost = (float(reliability) - 0.5) * 0.2
            brand_boost = max(0.0, (float(brand_fit_score) - 0.5) * 0.16)
            geometry_boost = max(0.0, (float(geometry_sim) - 0.5) * 0.24) if geometry_sim is not None else 0.0

            compat = self._compatibility_score(source, c, filters)
            c["compatibility"] = compat
            compatibility_boost = float(compat.get("total_boost") or 0.0)
            style_match_score = float(compat.get("style_match_score") or max(0.0, min(1.0, float(sim or 0.0))))

            catalog_conf = self._catalog_confidence_score(c)
            fit_conf = self._fit_confidence_score(c)
            review_conf = self._review_confidence_score(c)
            c["confidence_dimensions"] = {
                "fit": fit_conf,
                "style_match": self._dimension_payload(style_match_score),
                "catalog": self._dimension_payload(catalog_conf),
                "review": self._dimension_payload(review_conf),
            }
            overall_conf = (0.35 * fit_conf) + (0.30 * style_match_score) + (0.20 * catalog_conf) + (0.15 * review_conf)
            c["confidence_dimensions"]["overall"] = self._dimension_payload(overall_conf)

            c["score_breakdown"] = {
                "similarity": round(float(sim or 0.0), 6),
                "return_boost": round(float(return_boost), 6),
                "reliability_boost": round(float(reliability_boost), 6),
                "brand_boost": round(float(brand_boost), 6),
                "geometry_boost": round(float(geometry_boost), 6),
                "compatibility_boost": round(float(compatibility_boost), 6),
                "style_match_score": round(style_match_score, 6),
                "fit_confidence_score": round(fit_conf, 6),
                "catalog_confidence_score": round(catalog_conf, 6),
                "review_confidence_score": round(review_conf, 6),
            }
            
            c["rerank_score"] = sim * (1 + return_boost + reliability_boost + brand_boost + geometry_boost + compatibility_boost)
            c["score_breakdown"]["rerank_score"] = round(float(c["rerank_score"]), 6)

        enriched.sort(key=lambda x: x.get("rerank_score", 0), reverse=True)
        state["enriched"] = enriched
        return state

    def _node_stylist_grading(self, state: RecommenderState) -> RecommenderState:
        candidates = state.get("enriched", [])
        source = state.get("source", {})
        filters = state["filters"]
        
        llama_batch_size = min(12, len(candidates))
        if filters.compatibility_mode and getattr(self, '_color_harmony_llm_enabled', False) and llama_batch_size > 0:
            import logging
            logging.getLogger(__name__).info("LangGraph Agent: Stylist Agent grading %d candidates...", llama_batch_size)
            try:
                decisions = self._batch_outfit_match_decision(
                    source=source,
                    candidates=candidates[:llama_batch_size],
                    occasion=filters.occasion or "",
                    style_goal=filters.style_goal or ""
                )
                if getattr(self, '_last_trace', None) is not None:
                    counts = self._last_trace.setdefault("counts", {})
                    counts["llama_batch_size"] = llama_batch_size
                    counts["llama_decision_count"] = len(decisions or {})
                    counts["llama_grounded_count"] = 0
                    if not decisions:
                        counts["llama_empty_response"] = True

                for c in candidates[:llama_batch_size]:
                    cid = str(c.get("source_id") or c.get("id") or c.get("product_id"))
                    dec = decisions.get(cid)
                    if not dec:
                       dec = decisions.get(c.get("product_id")) or decisions.get(c.get("id"))

                    if isinstance(dec, dict) and dec:
                        fallback_descriptor = self._candidate_descriptor(c, category_hint=str(c.get("category") or ""))
                        sanitized_descriptor = self._sanitize_descriptor(dec.get("candidate_descriptor"), fallback=fallback_descriptor)
                        normalized_dec = dict(dec)
                        normalized_dec["candidate_descriptor"] = sanitized_descriptor
                        for key in [
                            "why_this_works",
                            "color_reason",
                            "pattern_reason",
                            "fit_reason",
                            "occasion_reason",
                            "fabric_reason",
                            "source_strategy_alignment_reason",
                            "styling_tip",
                            "avoidance_note",
                        ]:
                            normalized_dec[key] = self._replace_placeholder_descriptor(normalized_dec.get(key), descriptor=sanitized_descriptor)
                        grounding = dec.get("grounding") if isinstance(dec.get("grounding"), dict) else {}
                        reasoning_quality = self._reasoning_quality(normalized_dec, fallback_used=False, repair_pass_used=False)
                        c["llm_eval_result"] = normalized_dec
                        c["llm_provider"] = "groq_llama_scout"
                        
                        synthesized = self._compatibility_score(source, c, filters)
                        synthesized["why_this_works"] = normalized_dec.get("why_this_works") or synthesized.get("why_this_works")
                        synthesized["styling_tip"] = normalized_dec.get("styling_tip") or synthesized.get("styling_tip")
                        synthesized["candidate_descriptor"] = sanitized_descriptor
                        synthesized["style_match_score"] = max(0.0, min(1.0, float(normalized_dec.get("score_percentage", 50)) / 100.0))
                        synthesized["reasoning_quality"] = reasoning_quality
                        synthesized["grounding"] = grounding
                        synthesized["fabric_reason"] = normalized_dec.get("fabric_reason") or synthesized.get("fabric_reason")
                        synthesized["reason_quality_score"] = reasoning_quality.get("score")
                        c["compatibility"] = synthesized
                        c["reasons"] = []
                        if c["compatibility"].get("fabric_reason"):
                            c["reasons"].append({"type": "fabric_compatibility", "evidence": c["compatibility"].get("fabric_reason")})
                        if c["compatibility"].get("styling_tip"):
                            c["reasons"].append({"type": "style_alignment", "evidence": c["compatibility"].get("styling_tip")})
                        c["stylist_explanation"] = normalized_dec.get("why_this_works") or c["compatibility"].get("source_strategy_alignment_reason")
                        
                        style_match_score = c["compatibility"]["style_match_score"]
                        sim = float(c.get("similarity") or 0.0)
                        fit_conf = c.get("score_breakdown", {}).get("fit_confidence_score", 0.45)
                        catalog_conf = c.get("score_breakdown", {}).get("catalog_confidence_score", 0.65)
                        review_conf = c.get("score_breakdown", {}).get("review_confidence_score", 0.5)
                        return_boost = c.get("score_breakdown", {}).get("return_boost", 0.0)
                        
                        c["rerank_score"] = (
                            (0.18 * max(0.0, min(1.0, sim))) +
                            (0.42 * style_match_score) +
                            (0.18 * fit_conf) +
                            (0.10 * catalog_conf) +
                            (0.08 * review_conf) +
                            (0.04 * max(0.0, min(1.0, float(return_boost) * 6.5)))
                        )
                        c["score_breakdown"]["style_match_score"] = round(style_match_score, 6)
                        c["score_breakdown"]["rerank_score"] = round(c["rerank_score"], 6)

                        overall_conf = (0.35 * fit_conf) + (0.30 * style_match_score) + (0.20 * catalog_conf) + (0.15 * review_conf)
                        c["confidence_dimensions"]["style_match"] = self._dimension_payload(style_match_score)
                        c["confidence_dimensions"]["overall"] = self._dimension_payload(overall_conf)
                        
                        if getattr(self, '_last_trace', None) is not None and reasoning_quality.get("is_grounded"):
                            counts = self._last_trace.setdefault("counts", {})
                            counts["llama_grounded_count"] = int(counts.get("llama_grounded_count", 0)) + 1
            except Exception as e:
                import logging
                logging.getLogger(__name__).error("LLM batch evaluation failed: %s", e)
                
        candidates.sort(key=lambda x: x.get("rerank_score", 0.0), reverse=True)
        state["ranked"] = candidates
        return state

    def _node_build_results(self, state: RecommenderState) -> RecommenderState:
        ranked = state.get("ranked", [])
        source = state.get("source", {})
        limit = state.get("limit", 10)
        filters = state.get("filters")
        
        results = []
        sft_log_batch = []  # High-confidence pairs to persist for Phase 22 SFT dataset
        
        for item in ranked[:limit]:
            existing_reasons = item.get("reasons", [])
            det_reasons = self._build_reasons(item, source)
            
            for d in det_reasons:
                if not any(r.get("type") == d.type if isinstance(r, dict) else r.type == d.type for r in existing_reasons):
                    existing_reasons.append(d)
                    
            results.append(RecommendationResult(
                product_id=item.get("product_id", ""),
                source_id=item.get("source_id", ""),
                name=item.get("name", ""),
                brand=item.get("brand", ""),
                category=item.get("category", ""),
                gender=item.get("gender"),
                color=item.get("color"),
                price=item.get("price"),
                image_url=item.get("image_url"),
                similarity_score=item["similarity"],
                rerank_score=item["rerank_score"],
                source_type=item.get("source_type", "catalog"),
                buy_url=item.get("buy_url"),
                fit_note=item.get("fit_note"),
                style_tags=item.get("style_tags") or [],
                fabric_tags=item.get("fabric_tags") or [],
                occasion_tags=item.get("occasion_tags") or [],
                color_theory_tags=item.get("color_theory_tags") or [],
                return_summary=item.get("return_summary"),
                review_summary=item.get("review_summary"),
                confidence_summary=item.get("confidence_summary"),
                availability_summary=item.get("availability_summary"),
                price_change_summary=item.get("price_change_summary"),
                provenance_summary=item.get("provenance_summary"),
                reasons=[r if isinstance(r, dict) else r.to_dict() for r in existing_reasons],
                variant_size_matrix=item.get("variant_size_matrix") or [],
                primary_image_url=item.get("primary_image_url"),
                size_recommendation=item.get("size_recommendation"),
                size_recommendation_by_brand_chart=item.get("size_recommendation_by_brand_chart"),
                compatibility=item.get("compatibility"),
                score_breakdown=item.get("score_breakdown"),
                confidence_dimensions=item.get("confidence_dimensions"),
                stylist_explanation=item.get("stylist_explanation"),
            ))

            # Phase 22A: Collect high-confidence pairs for SFT dataset
            compat = item.get("compatibility") or {}
            llm_result = item.get("llm_eval_result") or {}
            score_pct = float(compat.get("style_match_score", 0)) * 100
            why = compat.get("why_this_works") or llm_result.get("why_this_works", "")
            if score_pct >= 65 and why and item.get("llm_provider"):
                sft_log_batch.append({
                    "source_garment_id": state.get("wardrobe_item_id"),
                    "candidate_product_id": item.get("product_id", ""),
                    "source_descriptor": source.get("category", ""),
                    "candidate_descriptor": compat.get("candidate_descriptor") or llm_result.get("candidate_descriptor", ""),
                    "why_this_works": why,
                    "styling_tip": compat.get("styling_tip") or llm_result.get("styling_tip", ""),
                    "fabric_reason": compat.get("fabric_reason") or llm_result.get("fabric_reason", ""),
                    "fit_reason": llm_result.get("fit_reason", ""),
                    "color_reason": llm_result.get("color_reason", ""),
                    "score_percentage": round(score_pct, 2),
                    "rerank_score": round(float(item.get("rerank_score", 0)), 6),
                    "occasion": getattr(filters, "occasion", "") or "",
                    "style_goal": getattr(filters, "style_goal", "") or "",
                    "llm_provider": item.get("llm_provider", ""),
                    "strategy_mode": getattr(filters, "strategy_mode", "") or "",
                })

        # Silently persist SFT log pairs — fire and forget, never block recommendations
        if sft_log_batch:
            try:
                self.supabase.table("outfit_recommendation_log").insert(sft_log_batch).execute()
            except Exception as _sft_e:
                logger.debug(f"SFT log write skipped: {_sft_e}")

        state["results"] = results
        return state


    def find_similar(
        self,
        wardrobe_item_id: str,
        limit: int = 10,
        filters: Optional[SimilarityFilters] = None,
    ) -> list[RecommendationResult]:
        from langgraph.graph import StateGraph, END
        filters = filters or SimilarityFilters()
        self._last_trace = {
            "retrieved": [],
            "enriched": [],
            "rejected": [],
            "final": [],
            "counts": {},
        }
        
        workflow = StateGraph(RecommenderState)
        
        workflow.add_node("style_analyst", self._node_style_analyst)
        workflow.add_node("catalog_search", self._node_catalog_search)
        workflow.add_node("fit_validation", self._node_fit_validation)
        workflow.add_node("stylist_grading", self._node_stylist_grading)
        workflow.add_node("build_results", self._node_build_results)

        workflow.set_entry_point("style_analyst")
        workflow.add_edge("style_analyst", "catalog_search")
        workflow.add_edge("catalog_search", "fit_validation")
        
        def route_after_fit(state: RecommenderState):
            if not state.get("enriched"):
                if state.get("search_iteration", 0) < 2:
                    return "catalog_search"
                return END
            return "stylist_grading"
            
        workflow.add_conditional_edges("fit_validation", route_after_fit, {
            "catalog_search": "catalog_search",
            "stylist_grading": "stylist_grading",
            END: END
        })
        
        def route_after_grading(state: RecommenderState):
            ranked = state.get("ranked", [])
            good = [c for c in ranked if c.get("rerank_score", 0) > 0.45]
            if len(good) < 2 and state.get("search_iteration", 0) < 2:
                import logging
                logging.getLogger(__name__).info(f"LangGraph Supervisor: Relaxing search filters and routing back to Catalog Search.")
                return "catalog_search"
            return "build_results"
            
        workflow.add_conditional_edges("stylist_grading", route_after_grading, {
            "catalog_search": "catalog_search",
            "build_results": "build_results"
        })
        
        workflow.add_edge("build_results", END)
        app = workflow.compile()
        
        initial_state: RecommenderState = {
            "wardrobe_item_id": wardrobe_item_id,
            "limit": limit,
            "filters": filters,
            "source": {},
            "tgt_categories": [],
            "search_iteration": 0,
            "shortlist_budget": 16 if filters.compatibility_mode else 50,
            "candidates": [],
            "enriched": [],
            "ranked": [],
            "results": [],
            "error": ""
        }
        
        try:
            final_state = app.invoke(initial_state)
            if "results" in final_state:
                self._last_trace["final"] = [self._candidate_trace_row(c, stage="final") for c in final_state.get("ranked", [])[:200]]
                return final_state["results"]
            return []
        except Exception as e:
            import logging
            import traceback
            logging.getLogger(__name__).error(f"LangGraph execution failed: {e}")
            traceback.print_exc()
            return []

    def _get_wardrobe_item(self, item_id: str) -> Optional[dict]:
        """Fetch user's wardrobe item with its embedding and metadata."""
        try:
            result = (
                self.supabase.table("user_wardrobe")
                .select("id, image_url, mask_url, embedding, category, color, fit_type, landmarks")
                .eq("id", item_id)
                .single()
                .execute()
            )
            return result.data
        except Exception as e:
            logger.error(f"Failed to fetch wardrobe item {item_id}: {e}")
            return None

    def get_source_context(self, item_id: str) -> Optional[dict]:
        """Public accessor used by post-ranking reasoner layer."""
        return self._get_wardrobe_item(item_id)

    def _vector_search(self, source: dict, filters: SimilarityFilters, limit: int, override_category: Optional[str] = None) -> list[dict]:
        """
        Run pgvector cosine similarity search.
        Uses raw SQL via Supabase RPC for the <-> operator.
        Falls back to Python-side filtering.
        """
        embedding = source.get("embedding")
        if not embedding:
            logger.warning("Source item has no embedding.")
            return []

        # Build embedding string for pgvector
        if isinstance(embedding, list):
            emb_str = "[" + ",".join(str(x) for x in embedding) + "]"
        else:
            emb_str = str(embedding)

        try:
            # Call stored function find_similar_products_gendered(query_embedding, limit)
            allowed_genders = self._allowed_gender_scope(filters)
            result = self.supabase.rpc(
                "find_similar_products_gendered",
                {
                    "query_embedding": emb_str,
                    "match_count": limit,
                    "filter_category": override_category if override_category is not None else (filters.category or source.get("category") or None),
                    "filter_color": filters.color or None,
                    "filter_max_price": filters.max_price or None,
                    "filter_genders": allowed_genders or None,
                }
            ).execute()
            return result.data or []
        except Exception as e:
            logger.warning(f"RPC find_similar_products failed ({e}), falling back to table scan.")
            return self._vector_search_fallback(emb_str, source, filters, limit)

    def _vector_search_fallback(self, emb_str: str, source: dict, filters: SimilarityFilters, limit: int) -> list[dict]:
        """Fallback: fetch recent products and compute similarity in Python (for dev/testing)."""
        import json, numpy as np

        query = (
            self.supabase.table("product_sources")
            .select("id, product_id, normalized_title, embedding, normalized_price, normalized_color, image_urls")
            .not_.is_("embedding", "null")
            .not_.is_("product_id", "null")
            .limit(200)
        )
        if filters.max_price:
            query = query.lte("normalized_price", filters.max_price)
        if filters.color:
            query = query.ilike("normalized_color", f"%{filters.color}%")

        result = query.execute()
        items = result.data or []
        allowed_genders = set(self._allowed_gender_scope(filters))
        requested_category = canonicalize_category(filters.category or "") if filters.category else None

        product_ids = [str(item.get("product_id")) for item in items if item.get("product_id")]
        product_meta: dict[str, dict[str, Any]] = {}
        if product_ids:
            try:
                meta_result = (
                    self.supabase.table("products")
                    .select("id,name,brand,category,category_override,gender,gender_override,primary_image_url")
                    .in_("id", product_ids[:200])
                    .execute()
                )
                product_meta = {str(row.get("id")): row for row in (meta_result.data or [])}
            except Exception:
                product_meta = {}

        # Parse query embedding
        qemb = source.get("embedding", [])
        if isinstance(qemb, str):
            qemb = json.loads(qemb)
        qvec = np.array(qemb, dtype=np.float32)
        qnorm = np.linalg.norm(qvec)
        if qnorm > 0:
            qvec = qvec / qnorm

        # Score candidates
        scored = []
        for item in items:
            meta = product_meta.get(str(item.get("product_id")) or "", {})
            effective_gender = str(meta.get("gender_override") or meta.get("gender") or "").strip().lower()
            effective_category = canonicalize_category(meta.get("category_override") or meta.get("category") or "")
            if allowed_genders and effective_gender and effective_gender not in allowed_genders:
                continue
            if requested_category and effective_category and effective_category != requested_category:
                continue
            emb = item.get("embedding", [])
            if isinstance(emb, str):
                try:
                    emb = json.loads(emb)
                except Exception:
                    continue
            vec = np.array(emb, dtype=np.float32)
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = vec / norm
            sim = float(np.dot(qvec, vec))
            scored.append({
                "source_id": item["id"],
                "product_id": item.get("product_id"),
                "name": meta.get("name") or item.get("normalized_title", ""),
                "brand": meta.get("brand"),
                "category": meta.get("category_override") or meta.get("category"),
                "gender": meta.get("gender_override") or meta.get("gender"),
                "color": item.get("normalized_color"),
                "price": item.get("normalized_price"),
                "image_url": meta.get("primary_image_url") or (item.get("image_urls") or [None])[0],
                "similarity": sim,
            })

        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:limit]

    def _enrich_candidates(self, candidates: list[dict], product_ids: list[str], source: dict) -> list[dict]:
        """Fetch brand, category, return policy and confidence facts for candidates."""
        if not product_ids:
            return candidates

        # Fetch product metadata
        meta_map = {}
        try:
            result = (
                self.supabase.table("products")
                .select(
                    "id, brand, category, name, gender, source_url, "
                    "gender_confidence, gender_source, gender_override, "
                    "category_confidence, category_source, category_override, "
                    "in_stock, availability_updated_at"
                )
                .in_("id", product_ids[:50])
                .execute()
            )
            for p in (result.data or []):
                meta_map[p["id"]] = p
        except Exception as e:
            logger.warning(f"Failed to fetch product metadata: {e}")

        # Fetch confidence facts for return score
        confidence_map = {}
        try:
            result = (
                self.supabase.table("confidence_facts")
                .select("product_id, measurement_reliability, return_summary, review_count, review_confidence, fit_sentiment, quality_sentiment, comfort_sentiment")
                .in_("product_id", product_ids[:50])
                .execute()
            )
            for cf in (result.data or []):
                confidence_map[cf["product_id"]] = cf
        except Exception as e:
            logger.warning(f"Failed to fetch confidence facts: {e}")

        landmark_map = {}
        try:
            result = (
                self.supabase.table("product_landmarks")
                .select("product_id,landmarks,reliability_score,avg_confidence")
                .in_("product_id", product_ids[:50])
                .execute()
            )
            for row in (result.data or []):
                landmark_map[row["product_id"]] = row
        except Exception:
            landmark_map = {}

        style_map = {}
        try:
            result = (
                self.supabase.table("product_style_attributes")
                .select("product_id,style_tags,occasion_tags,fabric_tags,color_theory_tags,confidence")
                .in_("product_id", product_ids[:50])
                .execute()
            )
            for row in (result.data or []):
                style_map[row["product_id"]] = row
        except Exception:
            style_map = {}

        brand_profile_map = self._get_brand_profile_map([meta_map.get(pid, {}).get("brand") for pid in product_ids])
        source_meta_map = {}
        try:
            result = (
                self.supabase.table("product_sources")
                .select("product_id,canonical_url,raw_data,source")
                .in_("product_id", product_ids[:100])
                .limit(300)
                .execute()
            )
            for row in (result.data or []):
                pid = row.get("product_id")
                if pid and pid not in source_meta_map:
                    source_meta_map[pid] = row
        except Exception:
            source_meta_map = {}

        # Merge
        enriched = []
        source_landmarks = source.get("landmarks") if isinstance(source, dict) else None
        for c in candidates:
            pid = c.get("product_id")
            meta = meta_map.get(pid, {})
            conf = confidence_map.get(pid, {})
            brand = meta.get("brand", c.get("brand", ""))
            brand_profile = brand_profile_map.get((brand or "").lower(), {})
            lm = landmark_map.get(pid, {})
            style = style_map.get(pid, {})

            measurement_rel = conf.get("measurement_reliability")
            if measurement_rel is None:
                measurement_rel = lm.get("reliability_score")

            geo_sim = None
            if source_landmarks and lm.get("landmarks"):
                try:
                    geo_sim = geometry_similarity(source_landmarks, lm.get("landmarks"))
                except Exception:
                    geo_sim = None
            src_meta = source_meta_map.get(pid, {})
            effective_category = (meta.get("category_override") or meta.get("category") or c.get("category", ""))
            override_gender = (meta.get("gender_override") or "").strip().lower() or None
            inferred_gender = override_gender or self._effective_gender(
                stored_gender=meta.get("gender", c.get("gender")),
                name=meta.get("name", c.get("name", "")),
                source_url=meta.get("source_url", c.get("source_url")),
                brand=brand,
                raw_data=(src_meta.get("raw_data") if isinstance(src_meta.get("raw_data"), dict) else None),
                source_name=src_meta.get("source"),
                canonical_url=src_meta.get("canonical_url"),
            )

            enriched.append({
                **c,
                "brand": brand,
                "category": effective_category,
                "name": meta.get("name", c.get("name", "")),
                "gender": inferred_gender,
                "raw_gender": meta.get("gender", c.get("gender")),
                "gender_confidence": meta.get("gender_confidence"),
                "gender_source": "override" if override_gender else meta.get("gender_source"),
                "category_confidence": meta.get("category_confidence"),
                "category_source": "override" if meta.get("category_override") else meta.get("category_source"),
                "source_url": meta.get("source_url", c.get("source_url")),
                "in_stock": meta.get("in_stock"),
                "availability_updated_at": meta.get("availability_updated_at"),
                "measurement_reliability": measurement_rel,
                "return_summary": conf.get("return_summary"),
                "review_count": conf.get("review_count"),
                "review_confidence": conf.get("review_confidence"),
                "fit_sentiment": conf.get("fit_sentiment"),
                "quality_sentiment": conf.get("quality_sentiment"),
                "comfort_sentiment": conf.get("comfort_sentiment"),
                "brand_fit_score": float(brand_profile.get("fit_confidence") or 0.6),
                "fit_note": brand_profile.get("fit_note"),
                "source_type": c.get("source_type", "catalog"),
                "buy_url": c.get("buy_url"),
                "geometry_similarity": geo_sim,
                "style_tags": style.get("style_tags") or [],
                "occasion_tags": style.get("occasion_tags") or [],
                "fabric_tags": style.get("fabric_tags") or [],
                "color_theory_tags": style.get("color_theory_tags") or [],
            })

        return enriched

    def _rerank(self, candidates: list[dict], source: dict, filters: SimilarityFilters) -> list[dict]:
        """
        Rerank candidates by a composite score:
          score = similarity * (1 + return_boost) * (1 + reliability_boost)
        """
        for c in candidates:
            sim = c.get("similarity", 0.0)
            return_summary = c.get("return_summary") or {}
            reliability = c.get("measurement_reliability") or 0.5
            brand_fit_score = c.get("brand_fit_score") or 0.6
            geometry_sim = c.get("geometry_similarity")

            # Return policy boost: max 0.15 for long return windows
            return_days = return_summary.get("return_window_days", 0) or 0
            return_boost = min(return_days / 200.0, 0.15)

            # Measurement reliability boost: max 0.10
            reliability_boost = (float(reliability) - 0.5) * 0.2

            # Brand fit prior boost: max 0.08
            brand_boost = max(0.0, (float(brand_fit_score) - 0.5) * 0.16)

            # Geometry boost (landmark similarity): max 0.12
            if geometry_sim is None:
                geometry_boost = 0.0
            else:
                geometry_boost = max(0.0, (float(geometry_sim) - 0.5) * 0.24)

            compat = self._compatibility_score(source, c, filters)
            c["compatibility"] = compat
            compatibility_boost = float(compat.get("total_boost") or 0.0)
            style_match_score = float(compat.get("style_match_score") or max(0.0, min(1.0, float(sim or 0.0))))

            catalog_conf = self._catalog_confidence_score(c)
            fit_conf = self._fit_confidence_score(c)
            review_conf = self._review_confidence_score(c)
            c["confidence_dimensions"] = {
                "fit": fit_conf,
                "style_match": self._dimension_payload(style_match_score),
                "catalog": self._dimension_payload(catalog_conf),
                "review": self._dimension_payload(review_conf),
            }
            overall_conf = (0.35 * fit_conf) + (0.30 * style_match_score) + (0.20 * catalog_conf) + (0.15 * review_conf)
            c["confidence_dimensions"]["overall"] = self._dimension_payload(overall_conf)

            c["score_breakdown"] = {
                "similarity": round(float(sim or 0.0), 6),
                "return_boost": round(float(return_boost), 6),
                "reliability_boost": round(float(reliability_boost), 6),
                "brand_boost": round(float(brand_boost), 6),
                "geometry_boost": round(float(geometry_boost), 6),
                "compatibility_boost": round(float(compatibility_boost), 6),
                "style_match_score": round(style_match_score, 6),
                "fit_confidence_score": round(fit_conf, 6),
                "catalog_confidence_score": round(catalog_conf, 6),
                "review_confidence_score": round(review_conf, 6),
            }
            if filters.compatibility_mode:
                # Compatibility-first ranking for outfit building.
                c["rerank_score"] = (
                    (0.18 * max(0.0, min(1.0, float(sim or 0.0)))) +
                    (0.42 * style_match_score) +
                    (0.18 * fit_conf) +
                    (0.10 * catalog_conf) +
                    (0.08 * review_conf) +
                    (0.04 * max(0.0, min(1.0, float(return_boost) * 6.5)))
                )
            else:
                c["rerank_score"] = sim * (1 + return_boost + reliability_boost + brand_boost + geometry_boost + compatibility_boost)
            c["score_breakdown"]["rerank_score"] = round(float(c["rerank_score"]), 6)

        candidates.sort(key=lambda x: x["rerank_score"], reverse=True)
        candidates.sort(key=lambda x: x["rerank_score"], reverse=True)

        llama_batch_size = min(12, len(candidates))
        if filters.compatibility_mode and self._color_harmony_llm_enabled and llama_batch_size > 0:
            logger.info("Running Groq Llama 4 Scout evaluation on top %d candidates...", llama_batch_size)
            try:
                decisions = self._batch_outfit_match_decision(
                    source=source,
                    candidates=candidates[:llama_batch_size],
                    occasion=filters.occasion or "",
                    style_goal=filters.style_goal or ""
                )

                if self._last_trace is not None:
                    counts = self._last_trace.setdefault("counts", {})
                    counts["llama_batch_size"] = llama_batch_size
                    counts["llama_decision_count"] = len(decisions or {})
                    counts["llama_grounded_count"] = 0
                    if not decisions:
                        counts["llama_empty_response"] = True

                for c in candidates[:llama_batch_size]:
                    cid = str(c.get("source_id") or c.get("id") or c.get("product_id"))
                    dec = decisions.get(cid)
                    if not dec:
                       dec = decisions.get(c.get("product_id")) or decisions.get(c.get("id"))

                    if isinstance(dec, dict) and dec:
                        fallback_descriptor = self._candidate_descriptor(c, category_hint=str(c.get("category") or ""))
                        sanitized_descriptor = self._sanitize_descriptor(dec.get("candidate_descriptor"), fallback=fallback_descriptor)
                        normalized_dec = dict(dec)
                        normalized_dec["candidate_descriptor"] = sanitized_descriptor
                        for key in [
                            "why_this_works",
                            "color_reason",
                            "pattern_reason",
                            "fit_reason",
                            "occasion_reason",
                            "fabric_reason",
                            "source_strategy_alignment_reason",
                            "styling_tip",
                            "avoidance_note",
                        ]:
                            normalized_dec[key] = self._replace_placeholder_descriptor(normalized_dec.get(key), descriptor=sanitized_descriptor)
                        grounding = dec.get("grounding") if isinstance(dec.get("grounding"), dict) else {}
                        reasoning_quality = self._reasoning_quality(normalized_dec, fallback_used=False, repair_pass_used=False)
                        c["llm_eval_result"] = normalized_dec
                        c["llm_provider"] = "groq_llama_scout"
                        # Validate the payload
                        synthesized = self._compatibility_score(source, c, filters)
                        synthesized["why_this_works"] = normalized_dec.get("why_this_works") or synthesized.get("why_this_works")
                        synthesized["styling_tip"] = normalized_dec.get("styling_tip") or synthesized.get("styling_tip")
                        synthesized["candidate_descriptor"] = sanitized_descriptor
                        synthesized["style_match_score"] = max(0.0, min(1.0, float(normalized_dec.get("score_percentage", 50)) / 100.0))
                        synthesized["reasoning_quality"] = reasoning_quality
                        synthesized["grounding"] = grounding
                        synthesized["fabric_reason"] = normalized_dec.get("fabric_reason") or synthesized.get("fabric_reason")
                        synthesized["reason_quality_score"] = reasoning_quality.get("score")
                        c["compatibility"] = synthesized
                        c["reasons"] = []
                        if c["compatibility"].get("fabric_reason"):
                            c["reasons"].append({"type": "fabric_compatibility", "evidence": c["compatibility"].get("fabric_reason")})
                        if c["compatibility"].get("styling_tip"):
                            c["reasons"].append({"type": "style_alignment", "evidence": c["compatibility"].get("styling_tip")})
                        c["stylist_explanation"] = normalized_dec.get("why_this_works") or c["compatibility"].get("source_strategy_alignment_reason")
                        
                        # Recalculate rerank_score incorporating LLM style_match_score
                        style_match_score = c["compatibility"]["style_match_score"]
                        sim = float(c.get("similarity") or 0.0)
                        fit_conf = c.get("score_breakdown", {}).get("fit_confidence_score", 0.45)
                        catalog_conf = c.get("score_breakdown", {}).get("catalog_confidence_score", 0.65)
                        review_conf = c.get("score_breakdown", {}).get("review_confidence_score", 0.5)
                        return_boost = c.get("score_breakdown", {}).get("return_boost", 0.0)
                        
                        if filters.compatibility_mode:
                            c["rerank_score"] = (
                                (0.18 * max(0.0, min(1.0, sim))) +
                                (0.42 * style_match_score) +
                                (0.18 * fit_conf) +
                                (0.10 * catalog_conf) +
                                (0.08 * review_conf) +
                                (0.04 * max(0.0, min(1.0, float(return_boost) * 6.5)))
                            )
                        else:
                             c["rerank_score"] = sim * (1.0 + style_match_score * 0.5)

                        if "score_breakdown" not in c:
                            c["score_breakdown"] = {}
                        c["score_breakdown"]["style_match_score"] = round(style_match_score, 6)
                        c["score_breakdown"]["rerank_score"] = round(c["rerank_score"], 6)

                        overall_conf = (0.35 * fit_conf) + (0.30 * style_match_score) + (0.20 * catalog_conf) + (0.15 * review_conf)
                        if "confidence_dimensions" not in c:
                            c["confidence_dimensions"] = {}
                        c["confidence_dimensions"]["style_match"] = self._dimension_payload(style_match_score)
                        c["confidence_dimensions"]["overall"] = self._dimension_payload(overall_conf)
                        if self._last_trace is not None and reasoning_quality.get("is_grounded"):
                            counts = self._last_trace.setdefault("counts", {})
                            counts["llama_grounded_count"] = int(counts.get("llama_grounded_count", 0)) + 1

            except Exception as e:
                logger.error("LLM batch evaluation failed: %s", e)
                if self._last_trace is not None:
                    counts = self._last_trace.setdefault("counts", {})
                    counts["llama_batch_size"] = llama_batch_size
                    counts["llama_decision_count"] = 0
                    counts["llama_grounded_count"] = 0
                    counts["llama_failed"] = True

            candidates.sort(key=lambda x: x.get("rerank_score", 0.0), reverse=True)

        return candidates

    def _dimension_payload(self, score: float) -> dict[str, Any]:
        s = max(0.0, min(1.0, float(score or 0.0)))
        label = "High" if s >= 0.8 else ("Medium" if s >= 0.6 else "Low")
        return {"score": round(s, 4), "label": label}

    def _fit_confidence_score(self, item: dict) -> float:
        rel = item.get("measurement_reliability")
        if rel is None:
            return 0.4
        try:
            return max(0.0, min(1.0, float(rel)))
        except Exception:
            return 0.4

    def _review_confidence_score(self, item: dict) -> float:
        rc = item.get("review_count")
        rconf = item.get("review_confidence")
        try:
            count_score = min(float(rc or 0) / 20.0, 1.0)
        except Exception:
            count_score = 0.0
        try:
            model_score = max(0.0, min(1.0, float(rconf))) if rconf is not None else 0.5
        except Exception:
            model_score = 0.5

        # NLP Sentiment boost: blend fit_sentiment and quality_sentiment if available
        nlp_boost = 0.0
        fit_sent = item.get("fit_sentiment")
        qual_sent = item.get("quality_sentiment")
        comfort_sent = item.get("comfort_sentiment")
        nlp_signals = 0
        nlp_sum = 0.0
        for s in [fit_sent, qual_sent, comfort_sent]:
            if s is not None:
                try:
                    nlp_sum += float(s)
                    nlp_signals += 1
                except Exception:
                    pass
        if nlp_signals > 0:
            avg_nlp = nlp_sum / nlp_signals
            # Scale NLP contribution: high sentiment boosts, low sentiment penalizes
            nlp_boost = (avg_nlp - 0.5) * 0.3  # range [-0.15, +0.15]

        base = max(0.0, min(1.0, 0.6 * count_score + 0.4 * model_score))
        return max(0.0, min(1.0, base + nlp_boost))

    def _catalog_confidence_score(self, item: dict) -> float:
        score = 0.55
        try:
            gconf = item.get("gender_confidence")
            if gconf is not None:
                score += (float(gconf) - 0.5) * 0.2
        except Exception:
            pass
        try:
            cconf = item.get("category_confidence")
            if cconf is not None:
                score += (float(cconf) - 0.5) * 0.2
        except Exception:
            pass
        if item.get("in_stock") is True:
            score += 0.05
        if item.get("availability_updated_at"):
            # Demote stale catalog freshness by age.
            try:
                from datetime import datetime, timezone
                dt = datetime.fromisoformat(str(item.get("availability_updated_at")).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                age_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
                if age_h > 24:
                    score -= 0.12
                elif age_h <= 4:
                    score += 0.05
            except Exception:
                pass
        return max(0.0, min(1.0, score))

    def _build_reasons(self, item: dict, source: dict) -> list[ReasonItem]:
        """Build structured explanation reasons for why this item was recommended."""
        reasons = []
        sim = item.get("similarity", 0)

        # 1. Outfit Compatibility Match
        # Forward explicit LLM styling reasons to the frontend Drawer
        comp = item.get("compatibility") or item.get("score_breakdown") or {}
        
        color_reason = comp.get("color_reason")
        fit_reason = comp.get("fit_reason")
        
        if not color_reason and not fit_reason:
            # Fallback for pure visual similarity mode
            if sim:
                pct = max(0, min(100, round(float(sim or 0) * 100)))
                if pct > 60:
                    reasons.append(ReasonItem(
                        type="visual_similarity",
                        evidence=f"Style pattern closely matches your item"
                    ))

        # 2. Category match
        if source.get("category") and item.get("category") == source.get("category"):
            reasons.append(ReasonItem(
                type="category_match",
                evidence=f"Same clothing type: {item['category']}"
            ))

        # 3. Color similarity
        sc, ic = source.get("color"), item.get("color")
        if sc and ic and sc.lower() == ic.lower():
            reasons.append(ReasonItem(
                type="color_match",
                evidence=f"Color family is close to your item: {ic}"
            ))

        # 4. Return policy
        ret = item.get("return_summary") or {}
        days = ret.get("return_window_days", 0) or 0
        if days >= 30:
            reasons.append(ReasonItem(
                type="return_policy",
                evidence=f"Easy returns: {days}-day window"
            ))

        # 5. Size confidence
        rel = item.get("measurement_reliability")
        if rel and float(rel) >= 0.8:
            reasons.append(ReasonItem(
                type="size_confidence",
                evidence=f"Strong fit guidance available for this item ({round(float(rel) * 100)}%)"
            ))

        geo = item.get("geometry_similarity")
        if geo is not None and float(geo) >= 0.70:
            reasons.append(ReasonItem(
                type="geometry_fit",
                evidence=f"Shape proportions are a strong match for your base item."
            ))

        # 6. Live web source transparency
        if item.get("source_type") == "live_web":
            reasons.append(ReasonItem(
                type="live_web_match",
                evidence="Found from live shopping results and checked against your profile."
            ))

        fit_note = item.get("fit_note")
        if fit_note:
            reasons.append(ReasonItem(
                type="brand_fit_prior",
                evidence=fit_note
            ))

        style_tags = item.get("style_tags") or []
        if style_tags:
            reasons.append(ReasonItem(
                type="style_alignment",
                evidence=f"Style tags aligned: {', '.join(style_tags[:3])}."
            ))

        compat = item.get("compatibility") or {}
        compat_reason_map = [
            ("color_harmony", compat.get("color_reason")),
            ("pattern_balance", compat.get("pattern_reason")),
            ("fit_balance", compat.get("fit_reason")),
            ("occasion_alignment", compat.get("occasion_reason")),
            ("fabric_compatibility", compat.get("fabric_reason")),
            ("source_strategy_alignment", compat.get("source_strategy_alignment_reason")),
        ]
        for reason_type, evidence in compat_reason_map:
            text = str(evidence or "").strip()
            if text and not self._contains_placeholder_language(text):
                reasons.append(ReasonItem(type=reason_type, evidence=text))

        return reasons

    def _get_brand_profile_map(self, brands: list[Optional[str]]) -> dict:
        normalized = sorted({(b or "").strip().lower() for b in brands if b})
        if not normalized:
            return {}
        try:
            result = (
                self.supabase.table("brand_fit_profiles")
                .select("brand,fit_confidence,fit_note")
                .in_("brand", normalized)
                .execute()
            )
            return {r["brand"].lower(): r for r in (result.data or [])}
        except Exception:
            return {}

    def _live_expand(self, source: dict, filters: SimilarityFilters, limit: int) -> list[dict]:
        try:
            from worker.live_catalog_retriever import LiveCatalogRetriever
            src_profile = self._source_visual_profile(source)
            palette = [str(c).strip().lower() for c in (src_profile.get("palette") or []) if str(c).strip()]
            primary = str(src_profile.get("primary_color") or source.get("color") or "").strip().lower()
            if primary and primary not in palette:
                palette.insert(0, primary)
            pattern = str(src_profile.get("pattern") or "").strip().lower()
            fit_vibe = str(src_profile.get("fit_vibe") or source.get("fit_type") or "").strip().lower()
            target_cat = (filters.category or "clothing").strip()
            gender_hint = "men's" if (filters.user_gender or "") == "male" else ("women's" if (filters.user_gender or "") == "female" else "")
            occasion = (filters.occasion or "").strip()
            style_goal = (filters.style_goal or filters.intent_query or "").strip()
            color_terms = " ".join(palette[:4])
            query_text = " ".join([
                gender_hint,
                (filters.intent_query or "").strip(),
                target_cat,
                color_terms,
                pattern,
                fit_vibe,
                occasion,
                style_goal,
                "outfit match",
            ]).strip()
            retriever = LiveCatalogRetriever(self.supabase)
            live = retriever.fetch_candidates(
                query_text=query_text,
                target_category=filters.category,
                max_price=filters.max_price,
                gender_hint=filters.user_gender,
                limit=limit,
            )
            # Normalize optional brand fit enrich for live rows.
            brand_profiles = self._get_brand_profile_map([r.get("brand") for r in live])
            for row in live:
                b = (row.get("brand") or "").lower()
                bp = brand_profiles.get(b, {})
                row["measurement_reliability"] = max(0.45, float(bp.get("fit_confidence") or 0.55))
                row["return_summary"] = row.get("return_summary") or {}
                row["brand_fit_score"] = float(bp.get("fit_confidence") or 0.55)
                row["fit_note"] = bp.get("fit_note")
                row["similarity"] = float(row.get("similarity") or 0.5)
                row["source_type"] = row.get("source_type") or "live_web"
            return live
        except Exception as e:
            logger.warning(f"live expansion failed: {e}")
            return []

    def _gender_match_for_user(self, row_gender: Optional[str], user_gender: Optional[str]) -> bool:
        if not user_gender:
            return True
        rg = (row_gender or "").strip().lower()
        ug = (user_gender or "").strip().lower()
        if not rg:
            return False
        if ug in {"male", "men", "man"}:
            return rg in {"male", "men", "man", "unisex"}
        if ug in {"female", "women", "woman"}:
            return rg in {"female", "women", "woman", "unisex"}
        if ug == "unisex":
            return rg == "unisex"
        return True

    def _apply_hard_filters(self, enriched: list[dict], source: dict, filters: SimilarityFilters) -> list[dict]:
        out: list[dict] = []
        rejected: list[dict] = []
        requested_category = (canonicalize_category(filters.category or "") or (filters.category or "").strip().lower() or None)
        allowed_categories = [
            canonicalize_category(c) or str(c).strip().lower()
            for c in (filters.allowed_categories or [])
            if str(c).strip()
        ]
        for e in enriched:
            reasons: list[str] = []
            # Hard price cap
            if filters.max_price is not None and e.get("price") is not None:
                try:
                    if float(e.get("price")) > float(filters.max_price):
                        reasons.append("price_above_max")
                except Exception:
                    pass

            # Hard gender filter (strict/no-exception for outfit mode)
            if filters.user_gender:
                if not self._gender_match_for_user(e.get("gender"), filters.user_gender):
                    reasons.append("gender_mismatch")
                if filters.strict_gender and not e.get("gender"):
                    # unknown gender rows are dropped in strict mode
                    reasons.append("unknown_gender_in_strict_mode")

            # Hard target category filter (strict outfit mode)
            if requested_category and filters.strict_category:
                if not self._strict_category_match(e, requested_category):
                    reasons.append("category_mismatch")
            elif filters.strict_category and allowed_categories:
                inferred = (infer_category(str(e.get("name") or ""), str(e.get("category") or "")) or "").strip().lower()
                if not inferred or inferred not in set(allowed_categories):
                    reasons.append("category_mismatch_default_strategy")

            if reasons:
                rejected.append({
                    **self._candidate_trace_row(e, stage="filtered_out"),
                    "filtered_out": True,
                    "rejection_reasons": reasons,
                })
                continue

            out.append(e)
        self._last_filter_rejections = rejected
        return out

    def _strict_category_match(self, item: dict, requested_category: str) -> bool:
        name = str(item.get("name") or "")
        row_category = str(item.get("category") or "")
        inferred = (infer_category(name, row_category) or "").strip().lower()
        req = (canonicalize_category(requested_category) or requested_category).strip().lower()
        if category_exclusion(req, row_category, name):
            return False
        if is_family_category(req):
            return inferred in set(family_children(req))
        return inferred == req

    def _source_visual_profile(self, source: dict) -> dict:
        landmarks = source.get("landmarks") if isinstance(source, dict) else {}
        vp = (landmarks or {}).get("visual_profile") if isinstance(landmarks, dict) else None
        if isinstance(vp, dict):
            return vp
        return {
            "primary_color": source.get("color"),
            "fit_vibe": source.get("fit_type"),
            "pattern": None,
            "style_cues": [],
            "color_palette": [source.get("color")] if source.get("color") else [],
        }

    def _candidate_pattern(self, item: dict) -> Optional[str]:
        text = f"{item.get('name') or ''} {' '.join(item.get('style_tags') or [])}".lower()
        if any(t in text for t in ["graphic", "print", "logo"]):
            return "graphic"
        if any(t in text for t in ["stripe", "striped"]):
            return "striped"
        if any(t in text for t in ["check", "plaid", "pattern"]):
            return "patterned"
        if any(t in text for t in ["solid", "minimal", "plain"]):
            return "solid"
        return None

    def _candidate_fit_vibe(self, item: dict) -> Optional[str]:
        text = f"{item.get('name') or ''} {item.get('fit_note') or ''}".lower()
        if any(t in text for t in ["oversized", "boxy"]):
            return "oversized"
        if any(t in text for t in ["relaxed", "loose", "wide leg", "wide-leg"]):
            return "relaxed"
        if any(t in text for t in ["slim", "skinny", "tailored"]):
            return "slim"
        if any(t in text for t in ["regular", "straight"]):
            return "regular"
        return None

    def _candidate_primary_color(self, item: dict) -> Optional[str]:
        c = (item.get("color") or "").strip().lower()
        if c and c not in {
            "unknown",
            "n/a",
            "na",
            "none",
            "null",
            "neutral",
            "standard",
            "neutral/standard",
            "mixed",
        }:
            return c
        text = f"{item.get('name') or ''} {' '.join(item.get('color_theory_tags') or [])} {' '.join(item.get('style_tags') or [])}".lower()
        for token in ["black", "white", "grey", "gray", "navy", "blue", "green", "olive", "brown", "beige", "cream", "red", "pink", "maroon", "burgundy", "charcoal", "khaki", "tan", "mustard"]:
            if token in text:
                return "grey" if token == "gray" else token
        return None

    def _extract_color_tokens(self, text: str) -> list[str]:
        raw = (text or "").lower()
        tokens: list[str] = []
        for token in [
            "black", "white", "grey", "gray", "navy", "blue", "green", "olive",
            "brown", "beige", "cream", "red", "pink", "maroon", "burgundy",
            "charcoal", "khaki", "tan", "mustard", "ash", "stone",
        ]:
            if token in raw:
                normalized = "grey" if token == "gray" else token
                if normalized not in tokens:
                    tokens.append(normalized)
        return tokens

    def _candidate_descriptor(self, item: dict, *, category_hint: str = "") -> str:
        parts: list[str] = []
        color = self._candidate_primary_color(item)
        fit = self._candidate_fit_vibe(item)
        category = (canonicalize_category(item.get("category") or category_hint or "") or item.get("category") or category_hint or "piece").replace("_", " ")
        if color:
            parts.append(color)
        if fit:
            parts.append(fit)
        parts.append(category)
        raw = " ".join([p for p in parts if p]).strip()
        fallback = " ".join([p for p in [fit, category] if p]).strip() or category or "piece"
        return self._sanitize_descriptor(raw, fallback=fallback)

    def _sanitize_descriptor(self, descriptor: Optional[str], *, fallback: str) -> str:
        text = str(descriptor or "").strip()
        if not text or self._contains_placeholder_language(text):
            return fallback
        if text.lower().startswith("unknown "):
            return fallback
        return text

    def _replace_placeholder_descriptor(self, text: Optional[str], *, descriptor: str) -> Optional[str]:
        raw = str(text or "").strip()
        if not raw:
            return None
        if "unknown" not in raw.lower():
            return raw
        if not descriptor:
            return raw
        replaced = re.sub(r"\bUnknown(?:\s+[A-Za-z-]+){0,3}\b", descriptor.title(), raw)
        replaced = re.sub(r"\bunknown(?:\s+[a-z-]+){0,3}\b", descriptor, replaced)
        return replaced

    def _source_strategy_context(self, source: dict) -> dict[str, Any]:
        src = self._source_visual_profile(source)
        vision = src.get("vision_analysis", {}) if isinstance(src, dict) else {}
        garment_breakdown = str((vision or {}).get("garment_breakdown") or "").strip()
        matching_strategy = str((vision or {}).get("matching_strategy") or "").strip()
        structured_strategy = (vision or {}).get("structured_strategy") if isinstance(vision, dict) else {}
        if not isinstance(structured_strategy, dict):
            structured_strategy = {}
        source_category = (canonicalize_category(source.get("category") or "") or source.get("category") or "piece").replace("_", " ")
        source_color = str(src.get("primary_color") or source.get("color") or "").strip().lower()
        if not source_color:
            gb_colors = self._extract_color_tokens(garment_breakdown)
            source_color = gb_colors[0] if gb_colors else ""
        palette = [str(c).strip().lower() for c in (src.get("color_palette") or []) if str(c).strip()]
        if source_color and source_color not in palette:
            palette.insert(0, source_color)
        source_descriptor = str((vision or {}).get("source_descriptor") or "").strip()
        if not source_descriptor:
            parts = []
            if source_color:
                parts.append(source_color)
            parts.append(source_category)
            source_descriptor = " ".join([p for p in parts if p]).strip()
        return {
            "garment_breakdown": garment_breakdown,
            "matching_strategy": matching_strategy,
            "structured_strategy": structured_strategy,
            "source_descriptor": source_descriptor,
            "source_category": source_category,
            "source_color": source_color,
            "palette": palette,
            "source_fit": str(src.get("fit_vibe") or source.get("fit_type") or "regular").strip().lower(),
            "source_pattern": str(src.get("pattern") or "solid").strip().lower(),
        }

    def _contains_placeholder_language(self, text: str) -> bool:
        raw = (text or "").strip().lower()
        if not raw:
            return True
        banned = [
            "unknown",
            "neutral/standard",
            "this piece",
            "base item",
            "base garment",
            "fits the kind of outfit you asked us to build",
            "works for everyday wear",
            "adds depth",
            "visually interesting",
            "solid foundation",
        ]
        return any(b in raw for b in banned)

    def _llm_reasoning_is_complete(self, payload: dict[str, Any]) -> bool:
        required = [
            "why_this_works",
            "color_reason",
            "fit_reason",
            "occasion_reason",
            "candidate_descriptor",
        ]
        for key in required:
            value = payload.get(key)
            if not isinstance(value, str) or not value.strip():
                return False
            if self._contains_placeholder_language(value):
                return False
        return True

    def _reasoning_quality(self, payload: dict[str, Any], *, fallback_used: bool = False, repair_pass_used: bool = False) -> dict[str, Any]:
        llm_fields = ["why_this_works", "candidate_descriptor"]
        fallback_fields = ["color_reason", "fit_reason", "occasion_reason", "candidate_descriptor"]
        
        has_llm = all(isinstance(payload.get(k), str) and payload.get(k).strip() for k in llm_fields)
        has_fallback = all(isinstance(payload.get(k), str) and payload.get(k).strip() for k in fallback_fields)
        has_required = has_llm or has_fallback
        
        check_fields = llm_fields if has_llm else fallback_fields
        placeholder = any(self._contains_placeholder_language(str(payload.get(k) or "")) for k in check_fields if payload.get(k) is not None)
        score = 0.0
        if has_required:
            score += 0.50
        if not placeholder:
            score += 0.20
        optional_present = sum(
            1
            for k in ["pattern_reason", "fabric_reason", "source_strategy_alignment_reason", "styling_tip"]
            if isinstance(payload.get(k), str) and payload.get(k).strip()
        )
        score += min(0.15, optional_present * 0.03)
        grounding = payload.get("grounding") or {}
        if isinstance(grounding, dict):
            score += 0.05 * sum(
                1 for flag in ["used_structured_strategy", "used_candidate_image", "used_candidate_text", "used_user_goal"]
                if grounding.get(flag)
            )
        if repair_pass_used:
            score -= 0.05
        if fallback_used:
            score -= 0.20
        return {
            "is_grounded": has_required and not placeholder and not fallback_used,
            "has_required_reason_fields": has_required,
            "contains_placeholder_language": placeholder,
            "fallback_used": fallback_used,
            "repair_pass_used": repair_pass_used,
            "score": round(max(0.0, min(1.0, score)), 4),
        }

    def _synthesize_strategy_alignment_reason(
        self,
        *,
        source_context: dict[str, Any],
        candidate_descriptor: str,
        candidate_color: Optional[str],
        candidate_fit: Optional[str],
        candidate_pattern: Optional[str],
        target_category: str,
        occasion: str,
    ) -> str:
        descriptor = candidate_descriptor or (target_category or "candidate item").replace("_", " ")
        structured = source_context.get("structured_strategy") or {}
        preferred_colors = [str(x).strip().lower() for x in (structured.get("preferred_color_families") or []) if str(x).strip()]
        occasion_modes = [str(x).strip().lower() for x in (structured.get("occasion_modes") or []) if str(x).strip()]
        preferred_fit_balance = str(structured.get("preferred_fit_balance") or "").strip().lower()
        preferred_pattern_balance = str(structured.get("preferred_pattern_balance") or "").strip().lower()
        if candidate_color and candidate_color in preferred_colors:
            return f"{descriptor.title()} stays inside the color direction from your garment analysis, so the outfit feels intentional rather than improvised."
        if occasion and occasion_modes and any(occasion in mode or mode in occasion for mode in occasion_modes):
            return f"{descriptor.title()} fits the occasion direction in your garment strategy instead of pulling the outfit into a different mood."
        if preferred_pattern_balance and candidate_pattern in {"solid", "minimal"}:
            return f"{descriptor.title()} follows your strategy by keeping the complementary piece visually cleaner while the source garment carries the detail."
        if preferred_fit_balance and candidate_fit in {"regular", "slim", "straight"}:
            return f"{descriptor.title()} follows your fit strategy by keeping the silhouette cleaner and more balanced against the source garment."
        return f"{descriptor.title()} stays close to the styling direction defined by your garment analysis, so the outfit reads as one deliberate look."

    def _compatibility_score(self, source: dict, item: dict, filters: SimilarityFilters) -> dict:
        if not filters.compatibility_mode:
            return {"total_boost": 0.0}

        strategy_ctx = self._source_strategy_context(source)
        structured_strategy = strategy_ctx.get("structured_strategy") or {}
        src_pattern = strategy_ctx["source_pattern"] or None
        src_fit = strategy_ctx["source_fit"] or None
        src_color = strategy_ctx["source_color"] or None
        src_category = (infer_category(source.get("category"), source.get("category")) if source.get("category") else None) or (source.get("category") or "")
        tgt_category = (canonicalize_category(filters.category or "") or (filters.category or "").lower() or "")

        cand_pattern = self._candidate_pattern(item)
        cand_fit = self._candidate_fit_vibe(item)
        cand_color = self._candidate_primary_color(item)
        candidate_descriptor = self._sanitize_descriptor(
            self._candidate_descriptor(item, category_hint=tgt_category or str(item.get("category") or "")),
            fallback=((canonicalize_category(item.get("category") or tgt_category or "") or item.get("category") or tgt_category or "piece").replace("_", " ")),
        )
        
        occasion = (filters.occasion or "").strip().lower()
        cand_occasions = [str(t).lower() for t in (item.get("occasion_tags") or [])]
        cand_fabrics = [str(t).lower() for t in (item.get("fabric_tags") or [])]

        total_boost = 0.0
        out: dict[str, object] = {}

        # 1. Core Review and Returns basic heuristics (retained for generic ranking boost)
        review_count = float(item.get("review_count") or 0)
        if review_count >= 20:
            total_boost += 0.03
        elif 0 < review_count < 5:
            total_boost -= 0.01
        
        ret = item.get("return_summary") or {}
        if ret.get("final_sale"):
            total_boost -= 0.03
        elif ret.get("free_returns"):
            total_boost += 0.02

        preferred_colors = [str(x).strip().lower() for x in (structured_strategy.get("preferred_color_families") or []) if str(x).strip()]
        avoid_colors = [str(x).strip().lower() for x in (structured_strategy.get("avoid_color_families") or []) if str(x).strip()]
        occasion_modes = [str(x).strip().lower() for x in (structured_strategy.get("occasion_modes") or []) if str(x).strip()]
        fabric_preferences = [str(x).strip().lower() for x in (structured_strategy.get("fabric_preferences") or []) if str(x).strip()]
        avoid_rules = [str(x).strip().lower() for x in (structured_strategy.get("avoid_rules") or []) if str(x).strip()]
        preferred_pattern_balance = str(structured_strategy.get("preferred_pattern_balance") or "").strip().lower()
        preferred_fit_balance = str(structured_strategy.get("preferred_fit_balance") or "").strip().lower()

        if cand_color and preferred_colors:
            if cand_color in preferred_colors:
                total_boost += 0.06
            elif cand_color in avoid_colors:
                total_boost -= 0.08
        if occasion and occasion_modes:
            if any(occasion in mode or mode in occasion for mode in occasion_modes):
                total_boost += 0.04
            else:
                total_boost -= 0.02
        if cand_fabrics and fabric_preferences:
            if any(any(pref in fabric for pref in fabric_preferences) for fabric in cand_fabrics):
                total_boost += 0.03
        if preferred_pattern_balance:
            if "clean_bottom" in preferred_pattern_balance or "clean bottom" in preferred_pattern_balance:
                if src_pattern in {"graphic", "striped", "patterned"} and (cand_pattern or "solid") in {"solid", "minimal"}:
                    total_boost += 0.05
                elif src_pattern in {"graphic", "striped", "patterned"} and (cand_pattern or "") in {"graphic", "striped", "patterned"}:
                    total_boost -= 0.05
        if preferred_fit_balance:
            if "roomy_top_cleaner_bottom" in preferred_fit_balance or "roomy top cleaner bottom" in preferred_fit_balance:
                if src_fit in {"oversized", "relaxed"} and (cand_fit or "regular") in {"regular", "slim"}:
                    total_boost += 0.05
        if avoid_rules:
            if any("avoid_loud_patterned_bottoms" in rule for rule in avoid_rules):
                if src_pattern in {"graphic", "striped", "patterned"} and (cand_pattern or "") in {"graphic", "striped", "patterned"}:
                    total_boost -= 0.07

        # 2. LLM Personal Stylist Evaluation
        # Instead of querying per-item, we pull from the pre-computed _rerank batched LLM results
        eval_result = item.get("llm_eval_result")
        style_match_score = 0.60 # Safe default
        repair_pass_used = False
        
        if eval_result:
            for key in [
                "color_reason",
                "pattern_reason",
                "fit_reason",
                "occasion_reason",
                "fabric_reason",
                "source_strategy_alignment_reason",
                "candidate_descriptor",
                "avoidance_note",
            ]:
                value = eval_result.get(key)
                if isinstance(value, str) and value.strip():
                    out[key] = value.strip()
            grounding = eval_result.get("grounding")
            if isinstance(grounding, dict):
                out["grounding"] = grounding
            
            # The LLM gives us a raw percentage out of 100.
            llm_score = eval_result.get("score_percentage")
            if llm_score is not None:
                style_match_score = float(llm_score) / 100.0
        else:
            # Deterministic fallback logic used during Pass 1
            fallback = self._color_harmony_fallback(
                src_color=(src_color or "neutral"),
                cand_color=(cand_color or "neutral"),
                src_pattern=(src_pattern or "solid"),
                tgt_category=tgt_category or (item.get("category") or "clothing"),
                occasion=occasion,
            )
            boost = fallback.get("boost", 0.0)
            style_match_score = 0.60 + (boost * 1.5)
            out["color_reason"] = self._synthesize_color_reason(
                source_context=strategy_ctx,
                candidate_color=cand_color,
                target_category=tgt_category or str(item.get("category") or "piece"),
                fallback_reason=str(fallback.get("reason") or "").strip(),
                candidate_descriptor=candidate_descriptor,
            )
            out["grounding"] = {
                "used_structured_strategy": bool(structured_strategy),
                "used_candidate_image": False,
                "used_candidate_text": True,
                "used_user_goal": bool(filters.occasion or filters.style_goal or filters.intent_query),
            }

        if not out.get("pattern_reason"):
            out["pattern_reason"] = self._synthesize_pattern_reason(
                src_pattern=src_pattern,
                cand_pattern=cand_pattern,
                target_category=tgt_category or str(item.get("category") or "piece"),
                source_category=src_category or str(source.get("category") or "piece"),
                style_goal=filters.style_goal,
                source_context=strategy_ctx,
                candidate_descriptor=candidate_descriptor,
            )
        if not out.get("fit_reason"):
            out["fit_reason"] = self._synthesize_fit_reason(
                src_fit=src_fit,
                cand_fit=cand_fit,
                source_category=src_category or str(source.get("category") or "piece"),
                target_category=tgt_category or str(item.get("category") or "piece"),
                fit_note=item.get("fit_note"),
                source_context=strategy_ctx,
                candidate_descriptor=candidate_descriptor,
            )
        if not out.get("occasion_reason"):
            out["occasion_reason"] = self._synthesize_occasion_reason(
                occasion=occasion,
                candidate_occasions=cand_occasions,
                target_category=tgt_category or str(item.get("category") or "piece"),
                style_goal=filters.style_goal,
                source_context=strategy_ctx,
                candidate_descriptor=candidate_descriptor,
            )
        if not out.get("fabric_reason"):
            out["fabric_reason"] = self._synthesize_fabric_reason(
                candidate_fabrics=cand_fabrics,
                target_category=tgt_category or str(item.get("category") or "piece"),
                occasion=occasion,
                source_context=strategy_ctx,
                candidate_descriptor=candidate_descriptor,
            )
        if not out.get("source_strategy_alignment_reason"):
            out["source_strategy_alignment_reason"] = self._synthesize_strategy_alignment_reason(
                source_context=strategy_ctx,
                candidate_descriptor=candidate_descriptor,
                candidate_color=cand_color,
                candidate_fit=cand_fit,
                candidate_pattern=cand_pattern,
                target_category=tgt_category or str(item.get("category") or "piece"),
                occasion=occasion,
            )
        if not out.get("candidate_descriptor"):
            out["candidate_descriptor"] = candidate_descriptor
        if not out.get("styling_tip"):
            pattern = str(src_pattern or "").strip().lower()
            if pattern in {"graphic", "striped", "patterned"}:
                out["styling_tip"] = f"Keep the rest of the outfit cleaner and more solid so {candidate_descriptor} supports the source garment instead of competing with it."
            else:
                out["styling_tip"] = f"Use {candidate_descriptor} as the anchor piece and keep the supporting items simple."
        if not out.get("why_this_works"):
            parts = [
                str(out.get("color_reason") or "").strip(),
                str(out.get("fit_reason") or "").strip(),
                str(out.get("occasion_reason") or "").strip(),
            ]
            parts = [p for p in parts if p and not self._contains_placeholder_language(p)]
            if parts:
                out["why_this_works"] = " ".join(parts[:3])
        fallback_used = not bool(eval_result)
        out["reasoning_quality"] = self._reasoning_quality(out, fallback_used=fallback_used, repair_pass_used=repair_pass_used)
        out["reason_quality_score"] = out["reasoning_quality"]["score"]
        if not out["reasoning_quality"]["is_grounded"]:
            style_match_score -= 0.12
            total_boost -= 0.05

        # Blend in organic vector similarity for granular variance
        raw_sim = float(item.get("similarity", 0.0) or 0.0)
        sim_variance = min(0.08, max(0.0, raw_sim * 0.1))
        
        style_match_score = style_match_score + sim_variance
        
        # Clamp bounds
        style_match_score = round(max(0.20, min(1.0, style_match_score)), 4)
        total_boost = round(max(-0.15, min(0.35, total_boost)), 4)

        out["total_boost"] = float(total_boost)
        out["style_match_score"] = float(style_match_score)
        return out

    def _synthesize_color_reason(
        self,
        *,
        source_context: dict[str, Any],
        candidate_color: Optional[str],
        target_category: str,
        fallback_reason: str = "",
        candidate_descriptor: str = "",
    ) -> str:
        strategy = str(source_context.get("matching_strategy") or "").strip()
        source_color = str(source_context.get("source_color") or "").strip().lower()
        palette = [str(x).strip().lower() for x in (source_context.get("palette") or []) if str(x).strip()]
        cand = (candidate_color or "").strip().lower()
        tgt = (target_category or "piece").replace("_", " ")
        descriptor = candidate_descriptor or f"this {tgt}"

        if strategy:
            if cand and cand in strategy.lower():
                return f"{descriptor.title()} follows the pairing direction in your styling strategy, which explicitly supports {cand} as a match."
            if palette:
                palette_text = ", ".join(palette[:3])
                return f"{descriptor.title()} stays inside the palette suggested by your garment analysis, keeping the outfit anchored around {palette_text}."
        if source_color and cand:
            return f"{descriptor.title()} complements the {source_color} tones in your uploaded piece without pulling attention away from it."
        if fallback_reason:
            return fallback_reason
        return f"{descriptor.title()} stays in a color family that keeps the outfit coordinated instead of feeling disconnected."

    def _synthesize_pattern_reason(
        self,
        *,
        src_pattern: Optional[str],
        cand_pattern: Optional[str],
        target_category: str,
        source_category: str,
        style_goal: Optional[str] = None,
        source_context: Optional[dict[str, Any]] = None,
        candidate_descriptor: str = "",
    ) -> str:
        src_p = (src_pattern or "solid").lower()
        cand_p = (cand_pattern or "solid").lower()
        tgt = (target_category or "piece").replace("_", " ")
        src_cat = (source_category or "piece").replace("_", " ")
        goal = (style_goal or "").lower()
        strategy = str((source_context or {}).get("matching_strategy") or "").strip()
        descriptor = candidate_descriptor or f"this {tgt}"

        if strategy:
            if src_p in {"graphic", "striped", "patterned"} and cand_p == "solid":
                return f"{descriptor.title()} follows your matching strategy by keeping the lower half cleaner while your {src_cat} carries the visual detail."
            if "minimal" in strategy.lower() or "clean" in strategy.lower():
                return f"{descriptor.title()} keeps the look controlled and clean, which matches the styling direction from your garment analysis."

        if src_p in {"graphic", "striped", "patterned"} and cand_p == "solid":
            return f"{descriptor.title()} keeps the {src_cat} as the focal point instead of competing with its pattern."
        if src_p == "solid" and cand_p in {"striped", "patterned"}:
            return f"The simpler {src_cat} gives {descriptor} room to add interest without making the outfit feel busy."
        if src_p == cand_p and cand_p in {"solid", "minimal"}:
            return f"Both pieces stay visually clean, so the outfit reads polished and easy to wear."
        if "bold" in goal or "streetwear" in goal:
            return f"The pattern mix feels intentional for a bolder look, especially with {descriptor} carrying the second visual detail."
        return f"The pattern balance stays controlled, so {descriptor} complements the {src_cat} without looking overloaded."

    def _synthesize_fit_reason(
        self,
        *,
        src_fit: Optional[str],
        cand_fit: Optional[str],
        source_category: str,
        target_category: str,
        fit_note: Optional[str] = None,
        source_context: Optional[dict[str, Any]] = None,
        candidate_descriptor: str = "",
    ) -> str:
        src_f = (src_fit or "regular").lower()
        cand_f = (cand_fit or "regular").lower()
        src_cat = (source_category or "piece").replace("_", " ")
        tgt = (target_category or "piece").replace("_", " ")
        descriptor = candidate_descriptor or f"this {tgt}"
        strategy = str((source_context or {}).get("matching_strategy") or "").strip().lower()

        if "balance" in strategy and src_f in {"oversized", "relaxed"} and cand_f in {"regular", "slim"}:
            return f"{descriptor.title()} follows your fit strategy by balancing the roomier {src_cat} with a cleaner, more controlled silhouette."
        if src_f in {"oversized", "relaxed"} and cand_f in {"regular", "slim"}:
            return f"{descriptor.title()} balances the roomier {src_cat}, so the outfit feels sharper and more proportionate."
        if src_f in {"slim"} and cand_f in {"regular", "relaxed"}:
            return f"The slightly easier {descriptor} fit softens the slimmer {src_cat}, which keeps the look balanced rather than rigid."
        if src_f == cand_f:
            return f"Both pieces sit in the same fit family, which makes the outfit feel consistent from top to bottom."
        if fit_note:
            return str(fit_note).strip()
        return f"The fit proportions of {descriptor} keep the overall silhouette balanced with your {src_cat}."

    def _synthesize_occasion_reason(
        self,
        *,
        occasion: str,
        candidate_occasions: list[str],
        target_category: str,
        style_goal: Optional[str] = None,
        source_context: Optional[dict[str, Any]] = None,
        candidate_descriptor: str = "",
    ) -> str:
        occ = (occasion or "").strip().lower()
        tgt = (target_category or "piece").replace("_", " ")
        goal = (style_goal or "").strip().lower()
        occ_tags = [str(x).strip().lower() for x in (candidate_occasions or []) if str(x).strip()]
        strategy = str((source_context or {}).get("matching_strategy") or "").strip()
        descriptor = candidate_descriptor or f"this {tgt}"

        if occ and occ_tags and occ in occ_tags:
            return f"{descriptor.title()} already reads well for {occ}, so it stays aligned with the occasion you asked for."
        if strategy and occ:
            return f"{descriptor.title()} stays close to the styling direction from your garment analysis while still fitting a {occ} outfit."
        if "office" in occ:
            return f"The cleaner structure of {descriptor} makes it easier to dress up for office or smart-casual settings."
        if "weekend" in occ or "casual" in occ:
            return f"{descriptor.title()} keeps the outfit relaxed and wearable for casual plans without feeling too plain."
        if "travel" in occ:
            return f"{descriptor.title()} fits a travel-friendly outfit because it stays versatile across repeated wears."
        if "dress" in goal or "elevated" in goal:
            return f"{descriptor.title()} helps elevate the outfit instead of keeping it too basic."
        return f"{descriptor.title()} stays aligned with the mood and level of polish you asked for."

    def _synthesize_fabric_reason(
        self,
        *,
        candidate_fabrics: list[str],
        target_category: str,
        occasion: str,
        source_context: Optional[dict[str, Any]] = None,
        candidate_descriptor: str = "",
    ) -> str:
        fabrics = [str(x).strip().lower() for x in (candidate_fabrics or []) if str(x).strip()]
        tgt = (target_category or "piece").replace("_", " ")
        occ = (occasion or "").strip().lower()
        descriptor = candidate_descriptor or f"this {tgt}"
        strategy = str((source_context or {}).get("matching_strategy") or "").strip().lower()

        if any(f in fabrics for f in ["cotton", "organic cotton", "jersey"]):
            return f"The cotton-based fabric keeps {descriptor} easy to wear and comfortable for repeat styling."
        if any(f in fabrics for f in ["linen", "breathable"]):
            return f"The lighter fabric helps {descriptor} feel breathable, which works well for a cleaner warm-weather outfit."
        if any(f in fabrics for f in ["wool", "merino", "knit"]):
            return f"The richer fabric gives {descriptor} a more elevated finish than a basic casual option."
        if strategy and ("structured" in strategy or "polished" in strategy):
            return f"The fabric profile on {descriptor} supports the cleaner finish suggested by your styling strategy."
        if "office" in occ:
            return f"The fabric profile on {descriptor} reads polished enough for a more put-together outfit."
        return f"The fabric on {descriptor} supports the outfit direction from your garment analysis without adding extra visual noise."

    def _batch_outfit_match_decision(
        self,
        source: dict,
        candidates: list[dict],
        occasion: str,
        style_goal: str,
    ) -> dict[str, Any]:
        if not candidates:
            return {}
            
        src_profile = self._source_visual_profile(source)
        src_category = (infer_category(source.get("category"), source.get("category")) if source.get("category") else None) or (source.get("category") or "")
        
        extracted_src_color = src_profile.get("primary_color") or source.get("color")
        if not extracted_src_color and src_profile.get("color_palette") and len(src_profile["color_palette"]) > 0:
            extracted_src_color = src_profile["color_palette"][0]
        if not extracted_src_color and source.get("landmarks") and isinstance(source["landmarks"], dict):
            extracted_src_color = (source["landmarks"].get("visual_profile") or {}).get("primary_color")
            if not extracted_src_color:
                colors = (source["landmarks"].get("visual_profile") or {}).get("color_palette") or []
                if colors:
                    extracted_src_color = colors[0]
        src_color = str(extracted_src_color or "").lower()
        
        src_pattern = str(src_profile.get("pattern") or "solid").lower()
        src_fit = str(src_profile.get("fit_vibe") or source.get("fit_type") or "regular").lower()
        
        vision_analysis = src_profile.get("vision_analysis", {})
        garment_breakdown = vision_analysis.get("garment_breakdown")
        matching_strategy = vision_analysis.get("matching_strategy")
        structured_strategy = vision_analysis.get("structured_strategy") if isinstance(vision_analysis, dict) else {}
        if not isinstance(structured_strategy, dict):
            structured_strategy = {}
        strategy_ctx = self._source_strategy_context(source)
        source_descriptor = str(vision_analysis.get("source_descriptor") if isinstance(vision_analysis, dict) else "").strip()
        if not source_descriptor:
            source_descriptor = str(strategy_ctx.get("source_descriptor") or src_category or "source garment")
        
        vision_context = ""
        if garment_breakdown and matching_strategy:
            vision_context = (
                "\n=== EXPERT WARDROBE ANALYSIS (SOURCE GARMENT) ===\n"
                f"Source Descriptor: {source_descriptor}\n"
                f"Garment Breakdown: {garment_breakdown}\n"
                f"Matching Strategy: {matching_strategy}\n"
                f"Structured Strategy: {json.dumps(structured_strategy, ensure_ascii=True)}\n"
            )
        
        try:
            # 1. Download and resize images concurrently
            def fetch_image(idx: str, url: str) -> Optional[tuple[str, Image.Image]]:
                if not url: return None
                try:
                    resp = requests.get(
                        url,
                        timeout=(5, 20),
                        headers={
                            "User-Agent": "Mozilla/5.0 AIStylist/1.0",
                            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                        },
                    )
                    if resp.status_code == 200:
                        img = Image.open(io.BytesIO(resp.content)).convert("RGB")
                        img.thumbnail((256, 256))
                        return (idx, img)
                except Exception as e:
                    logger.warning(f"Failed to fetch image for {idx}: {e}")
                return None
            
            image_urls_to_fetch = []
            if source.get("mask_url"):
                image_urls_to_fetch.append(("source", source["mask_url"]))
            elif source.get("image_url"):
                image_urls_to_fetch.append(("source", source["image_url"]))
                
            for i, c in enumerate(candidates):
                cid = str(c.get("source_id") or c.get("id") or c.get("product_id") or f"idx_{i}")
                url = c.get("image_url") or c.get("product_image_url")
                if url:
                    image_urls_to_fetch.append((cid, url))
                    
            images_map = {}
            if image_urls_to_fetch:
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, len(image_urls_to_fetch))) as executor:
                    futures = [executor.submit(fetch_image, idx, url) for idx, url in image_urls_to_fetch]
                    for future in concurrent.futures.as_completed(futures):
                        result = future.result()
                        if result:
                            images_map[result[0]] = result[1]
                            
            def _pil_to_b64(img: Image.Image) -> str:
                buffered = io.BytesIO()
                img.save(buffered, format="JPEG", quality=85)
                return "data:image/jpeg;base64," + base64.b64encode(buffered.getvalue()).decode("utf-8")
            
            # Ensure we have our API key
            api_key = os.getenv("GROQ_API_KEY")
            if not api_key:
                logger.warning("GROQ_API_KEY not found. Skipping Llama 4 Scout evaluation.")
                if self._last_trace is not None:
                    counts = self._last_trace.setdefault("counts", {})
                    counts["llama_failed"] = True
                    counts["llama_error"] = "missing_groq_api_key"
                return {}
                
            from openai import OpenAI
            client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=api_key)

            wardrobe_context = ""
            if getattr(self, "user_id", None) and self.supabase:
                try:
                    wardrobe_resp = self.supabase.table("user_wardrobe").select("category, color, fit_type").eq("user_id", self.user_id).order("created_at", desc=True).limit(10).execute()
                    if wardrobe_resp.data:
                        w_lines = []
                        for idx, w in enumerate(wardrobe_resp.data):
                            item_type = w.get("category") or "clothing"
                            item_color = w.get("color") or "unknown color"
                            item_fit = w.get("fit_type") or "regular fit"
                            w_lines.append(f"- {item_color} {item_type} ({item_fit})")
                        wardrobe_context = "\\n=== USER WARDROBE CONTEXT (Top 10 Recent) ===\\n" + "\\n".join(w_lines) + "\\nNote: Tailor your 'Why this works' responses to personally reflect how the candidate pieces complement the items they already own, maximizing wardobe versatility.\\n"
                except Exception as e:
                    logger.warning(f"Failed to fetch wardrobe context: {e}")

            def evaluate_chunk(chunk_candidates: list[dict]) -> dict[str, Any]:
                prompt_cands = []
                for i, c in enumerate(chunk_candidates):
                    cid = str(c.get("source_id") or c.get("id") or c.get("product_id") or f"idx_{i}")
                    descriptor = self._candidate_descriptor(c, category_hint=str(c.get("category") or ""))
                    prompt_cands.append(
                        f"Candidate ID: {cid}\n"
                        f"Brand: {c.get('brand') or 'n/a'}\n"
                        f"Name: {c.get('name') or 'n/a'}\n"
                        f"Type: {c.get('category') or 'clothing'}\n"
                        f"Descriptor: {descriptor}\n"
                        f"Fabric tags: {', '.join([str(t) for t in (c.get('fabric_tags') or [])]) or 'none'}\n"
                        f"Occasion tags: {', '.join([str(t) for t in (c.get('occasion_tags') or [])]) or 'none'}\n"
                    )
                
                cands_str = "\n".join(prompt_cands)
                
                prompt_text = (
                    "You are an elite personal fashion stylist. Evaluate how well EACH candidate matches the source garment to form a cohesive outfit.\n"
                    "Look at the source and candidate images first. Then use the source garment breakdown, matching strategy, and structured strategy as your styling plan.\n"
                    "Return ONE strict JSON object where each key is the exact Candidate ID and each value has ONLY these keys:\n"
                    "- score_percentage: integer 35-99\n"
                    "- why_this_works: 2-3 sentences in natural stylist language explaining exactly how this candidate pairs with the source garment; mention one visible source detail and one visible candidate detail\n"
                    "- candidate_descriptor: a concrete descriptor like 'charcoal tapered trouser' or 'cream straight chino'\n"
                    "- styling_tip: one practical instruction for how to wear this look or what to keep solid/simple\n"
                    "- fabric_reason: 1 short stylistic sentence on how the candidate's fabric complements the outfit\n"
                    "- grounding: object with booleans is_grounded, used_structured_strategy, used_candidate_image, used_candidate_text, used_user_goal\n\n"
                    "CRITICAL RULES:\n"
                    "1) Return ONLY a valid JSON dictionary mapping Candidate ID to the evaluation object.\n"
                    "2) Be specific to each candidate and avoid template language.\n"
                    "3) NEVER use the words 'unknown', 'base item', 'base garment', 'this piece', or 'neutral/standard'.\n"
                    "4) STRICTLY adhere to the Matching Strategy and Structured Strategy provided below.\n"
                    "5) Each candidate response must mention at least one concrete visual detail unique to that candidate such as color, leg shape, fabric feel, pattern, or structure.\n"
                    "6) why_this_works must read like a human stylist recommendation, not a generic attribute summary.\n"
                    "7) Explain exactly how the candidate supports the source garment instead of only describing the candidate by itself.\n"
                    "8) If the source garment has stripes or a graphic, explicitly explain how the candidate keeps the outfit balanced.\n"
                    "9) Do not reuse generic phrases like 'visually interesting', 'adds depth', 'works for everyday wear', 'solid foundation', or 'fits the kind of outfit you asked'.\n"
                    "10) Prefer fewer strong matches over weak generic matches.\n\n"
                    f"=== USER'S SOURCE GARMENT TEXT ===\n"
                    f"Type: {src_category}\n"
                    f"Descriptor: {source_descriptor}\n"
                    f"Color: {src_color or 'see image'}\n"
                    f"Pattern: {src_pattern}\n"
                    f"Fit/Vibe: {src_fit}\n"
                    f"{vision_context}\n"
                    f"=== USER INTENT ===\n"
                    f"Occasion: {occasion or 'General / Everyday'}\n"
                    f"Goal Prompt: {style_goal or 'Find a good compliment.'}\n"
                    f"{wardrobe_context}\n"
                    f"=== CANDIDATES TEXT DATA ===\n"
                    f"{cands_str}\n\n"
                    "=== IMAGES ===\n"
                )
                
                prompt_contents = [{"type": "text", "text": prompt_text}]
                
                if "source" in images_map:
                    prompt_contents.append({"type": "text", "text": "Image of Source Garment:"})
                    prompt_contents.append({"type": "image_url", "image_url": {"url": _pil_to_b64(images_map["source"])}})
                
                for i, c in enumerate(chunk_candidates):
                    cid = str(c.get("source_id") or c.get("id") or c.get("product_id") or f"idx_{i}")
                    if cid in images_map:
                        prompt_contents.append({"type": "text", "text": f"Image of Candidate ID {cid}:"})
                        prompt_contents.append({"type": "image_url", "image_url": {"url": _pil_to_b64(images_map[cid])}})

                try:
                    chat = client.chat.completions.create(
                        model="meta-llama/llama-4-scout-17b-16e-instruct",
                        messages=[
                            {"role": "system", "content": "Return only valid JSON. Do not wrap the response in markdown fences."},
                            {"role": "user", "content": prompt_contents},
                        ],
                        temperature=0.1,
                        max_tokens=3000,
                        response_format={"type": "json_object"}
                    )
                    text = (chat.choices[0].message.content or "").strip()
                except Exception as first_error:
                    if self._last_trace is not None:
                        counts = self._last_trace.setdefault("counts", {})
                        counts["llama_first_attempt_error"] = str(first_error)
                    chat = client.chat.completions.create(
                        model="meta-llama/llama-4-scout-17b-16e-instruct",
                        messages=[
                            {"role": "system", "content": "Return only valid JSON. Do not add commentary or markdown fences."},
                            {"role": "user", "content": prompt_contents},
                        ],
                        temperature=0.1,
                        max_tokens=3000,
                    )
                    text = (chat.choices[0].message.content or "").strip()
                return text

            # Run in chunks of 4 because Llama 4 Scout enforces a strict max of 5 images per request
            chunk_size = 4
            candidate_chunks = [candidates[i:i + chunk_size] for i in range(0, len(candidates), chunk_size)]
            
            all_raw_text = []
            normalized = {}
            
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(candidate_chunks))) as executor:
                futures = [executor.submit(evaluate_chunk, chunk) for chunk in candidate_chunks]
                for future in concurrent.futures.as_completed(futures):
                    try:
                        text = future.result()
                        if text:
                            all_raw_text.append(text)
                            parsed = self._extract_json_payload(text)
                            normalized.update(self._normalize_llama_decisions(parsed))
                    except Exception as e:
                        logger.error(f"Chunk evaluation failed: {e}")

            if self._last_trace is not None:
                counts = self._last_trace.setdefault("counts", {})
                counts["llama_raw_response_preview"] = ("\n---\n".join(all_raw_text))[:1200]
                counts["llama_image_count"] = len(images_map)
                counts["llama_candidate_image_count"] = len([k for k in images_map.keys() if k != "source"])
                counts["llama_decision_keys"] = list(normalized.keys())[:32]
            return normalized
        except Exception as e:
            logger.error("Groq Llama 4 Scout outfit reasoning failed: %s", e)
            if self._last_trace is not None:
                counts = self._last_trace.setdefault("counts", {})
                counts["llama_failed"] = True
                counts["llama_error"] = str(e)
            return {}

    def _normalize_llama_decisions(self, parsed: Any) -> dict[str, Any]:
        if isinstance(parsed, dict):
            direct_items = {str(k): v for k, v in parsed.items() if isinstance(v, dict)}
            if direct_items:
                return direct_items
            for wrapper_key in ("results", "candidates", "recommendations", "items", "matches", "evaluations"):
                wrapped = parsed.get(wrapper_key)
                if isinstance(wrapped, list):
                    normalized: dict[str, Any] = {}
                    for row in wrapped:
                        if not isinstance(row, dict):
                            continue
                        key = row.get("candidate_id") or row.get("id") or row.get("source_id") or row.get("product_id")
                        if key:
                            normalized[str(key)] = row
                    if normalized:
                        return normalized
            return {}

        if isinstance(parsed, list):
            normalized: dict[str, Any] = {}
            for row in parsed:
                if not isinstance(row, dict):
                    continue
                key = row.get("candidate_id") or row.get("id") or row.get("source_id") or row.get("product_id")
                if key:
                    normalized[str(key)] = row
            return normalized

        return {}

    def _extract_json_payload(self, text: str) -> Any:
        raw = (text or "").strip()
        if not raw:
            return {}
        if "```" in raw:
            raw = raw.replace("```json", "").replace("```", "").strip()
        try:
            return json.loads(raw)
        except Exception:
            pass
        start_obj = raw.find("{")
        end_obj = raw.rfind("}")
        if start_obj != -1 and end_obj != -1 and end_obj > start_obj:
            try:
                return json.loads(raw[start_obj:end_obj + 1])
            except Exception:
                pass
        start_arr = raw.find("[")
        end_arr = raw.rfind("]")
        if start_arr != -1 and end_arr != -1 and end_arr > start_arr:
            try:
                return json.loads(raw[start_arr:end_arr + 1])
            except Exception:
                pass
        return {}

    def _color_harmony_fallback(self, *, src_color: str, cand_color: str, src_pattern: Optional[str], tgt_category: str = "", occasion: str = "") -> dict[str, Any]:
        src = (src_color or "").lower()
        cand = (cand_color or "").lower()
        
        # Base neutrals that pair with everything
        neutrals = {"black", "white", "grey", "navy", "beige", "cream", "brown", "olive"}
        # Earth tones
        earth = {"brown", "olive", "beige", "cream", "rust", "camel"}
        # Cool tones
        cool = {"blue", "navy", "grey", "silver"}
        # Warm tones
        warm = {"red", "pink", "orange", "yellow"}
        
        # Calculate a granular heuristic boost instead of 3 flat buckets
        boost = 0.0
        reason = ""
        
        # 1. Exact match
        if src == cand and cand != "":
            boost += 0.05
            reason = f"Monochromatic color family ({cand}) creates a cohesive silhouette."
            if tgt_category in {"suits", "sets"}:
                boost += 0.05
        # 2. Universal neutrals
        elif src in neutrals or cand in neutrals:
            boost += 0.09 if (src_pattern in {"graphic", "striped", "patterned"}) else 0.07
            reason = f"{cand.title()} pairs flawlessly with {src} as a neutral anchor."
            if src == "black" and cand == "navy" or src == "navy" and cand == "black":
                 boost -= 0.03 # Navy+Black is tricky
        # 3. Tone matching
        elif (src in earth and cand in earth) or (src in cool and cand in cool) or (src in warm and cand in warm):
            boost += 0.06
            reason = f"{cand.title()} and {src.title()} share complementary color temperatures."
        # 4. Colorful contrast
        else:
            boost += 0.03
            reason = f"High contrast {cand.title()} provides a bold pairing for {src.title()}."
            
        # Add slight predictable organic "salt" variant out of 0.015 based on string lengths
        # so items don't all clump onto the exact same percentage
        salt = ((len(src) + len(cand)) % 15) / 1000.0
        boost += salt

        return {"boost": round(boost, 4), "reason": reason, "source": "deterministic_compatibility"}

    def _candidate_trace_row(self, row: dict, stage: str) -> dict[str, Any]:
        compat = row.get("compatibility") or {}
        llm_eval = row.get("llm_eval_result") or {}
        return {
            "stage": stage,
            "product_id": row.get("product_id"),
            "source_id": row.get("source_id") or row.get("id"),
            "source_type": row.get("source_type", "catalog"),
            "source_url": row.get("source_url"),
            "name": row.get("name"),
            "brand": row.get("brand"),
            "category": row.get("category"),
            "gender": row.get("gender"),
            "price": row.get("price"),
            "similarity": row.get("similarity"),
            "rerank_score": row.get("rerank_score"),
            "score_breakdown": row.get("score_breakdown") or {},
            "confidence_dimensions": row.get("confidence_dimensions") or {},
            "compatibility": compat,
            "reasons": row.get("reasons") if isinstance(row.get("reasons"), list) else [],
            "metadata": {
                "llm_used": bool(llm_eval),
                "llm_provider": row.get("llm_provider"),
                "llm_eval_result": llm_eval if isinstance(llm_eval, dict) else {},
                "compatibility": compat,
                "reasoning_quality": compat.get("reasoning_quality") or {},
                "grounding": compat.get("grounding") or {},
                "source_strategy_alignment_reason": compat.get("source_strategy_alignment_reason"),
                "candidate_descriptor": compat.get("candidate_descriptor"),
                "reason_quality_score": compat.get("reason_quality_score"),
            },
        }

    def _effective_gender(
        self,
        *,
        stored_gender: Optional[str],
        name: Optional[str],
        source_url: Optional[str],
        brand: Optional[str],
        raw_data: Optional[dict] = None,
        source_name: Optional[str] = None,
        canonical_url: Optional[str] = None,
    ) -> Optional[str]:
        sg = (stored_gender or "").strip().lower()
        inferred = infer_gender(
            raw_data=raw_data or {},
            normalized_title=name,
            canonical_url=canonical_url or source_url,
            source=source_name or brand,
        )
        inferred_norm = (inferred or "").strip().lower()
        # If inference is explicit men/women, trust it over conflicting stored value.
        if inferred_norm in {"men", "women"}:
            if inferred_norm == "men":
                return "male"
            if inferred_norm == "women":
                return "female"
        if inferred_norm == "unisex" and not sg:
            return "unisex"
        return sg or None
