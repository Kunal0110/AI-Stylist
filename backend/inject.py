import sys

GRAPH_NODES = """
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
        
        results = []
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
"""

with open("worker/recommender.py", "r") as f:
    lines = f.readlines()

for i, line in enumerate(lines):
    if line.startswith("    def _get_wardrobe_item"):
        insert_idx = i
        break

lines.insert(insert_idx, GRAPH_NODES + "\n")

with open("worker/recommender.py", "w") as f:
    f.writelines(lines)
    
print("injected")
