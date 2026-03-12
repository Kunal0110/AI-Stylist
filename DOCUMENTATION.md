# AI Stylist — Technical Documentation

> **Last Updated:** 2026-03-11

---

## Table of Contents

1. [Overview](#overview)
2. [Tech Stack](#tech-stack)
3. [Project Structure](#project-structure)
4. [System Architecture](#system-architecture)
5. [Core Pipeline: How Recommendations Work](#core-pipeline)
6. [ML Models & Intelligence Layers](#ml-models)
7. [Database Schema](#database-schema)
8. [API Endpoints](#api-endpoints)
9. [Advanced ML Phases (19–22)](#advanced-ml)
10. [Setup & Development](#setup)
11. [Operational Commands](#operations)
12. [Environment Variables](#env-vars)

---

## Overview

AI Stylist is an end-to-end AI fashion recommendation system that combines computer vision, vector similarity search, large language model reasoning, and NLP sentiment analysis to deliver personalized outfit recommendations.

**What it does:**
- User uploads a garment photo → Gemini Vision extracts structured attributes (color, fabric, silhouette, landmarks)
- FashionCLIP generates a 512-dim embedding → pgvector finds visually similar catalog items
- LangGraph orchestrates a multi-agent pipeline: style analysis → catalog search → fit validation → Llama 4 Scout grading
- Each recommendation includes explainable reasoning: "why this works," styling tips, fabric/fit/color analysis
- NLP sentiment analysis extracts fit/quality/comfort signals from product reviews
- RLHF-ready telemetry captures user interactions (save/dismiss/purchase) for future model alignment

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | Next.js 14 (App Router) + TypeScript + Tailwind CSS |
| **Backend API** | FastAPI (Python 3.11) |
| **Background Worker** | Celery + Redis (Upstash) |
| **Database** | Supabase (PostgreSQL 15 + pgvector) |
| **Vector Search** | pgvector cosine similarity (`<=>` operator) |
| **Vision Model** | Google Gemini 2.5 Flash (garment analysis, structured extraction) |
| **Embedding Model** | FashionCLIP (fashion-domain CLIP, 512-dim vectors) |
| **LLM Grading** | Llama 4 Scout 17B via Groq API (style match scoring) |
| **NLP Sentiment** | DistilBERT-MNLI via HuggingFace Transformers (zero-shot classification) |
| **Landmark Detection** | HRNet-W48 (DeepFashion2-trained, optional) + Gemini Vision fallback |
| **Authentication** | Supabase Auth (JWT) |
| **Hosting** | Google Cloud Run (API + Worker) |
| **CI/CD** | GitHub Actions |

---

## Project Structure

```
/ai-stylist
├── /backend                    # Python backend
│   ├── /api                   # FastAPI application
│   │   ├── main.py           # App entrypoint, router registration
│   │   ├── /routers          # Route handlers
│   │   │   ├── experience.py # Main recommendation endpoints
│   │   │   ├── wardrobe.py   # Wardrobe upload/management
│   │   │   ├── products.py   # Product catalog browsing
│   │   │   ├── telemetry.py  # RLHF interaction tracking
│   │   │   ├── vton.py       # Virtual try-on (feature-flagged)
│   │   │   └── gdpr.py       # Privacy/data deletion
│   │   └── /middleware        # Auth, rate limiting, request context
│   ├── /worker                # Celery background tasks + ML logic
│   │   ├── tasks.py          # Celery task definitions
│   │   ├── recommender.py    # LangGraph recommendation pipeline (2400+ lines)
│   │   ├── garment_analyzer.py  # Gemini Vision garment analysis
│   │   ├── nlp_sentiment.py  # DistilBERT review sentiment analysis
│   │   ├── category_taxonomy.py # Category normalization
│   │   └── fit_reliability.py   # HRNet landmark calibration
│   ├── export_sft_dataset.py  # Phase 22A: SFT training data export
│   ├── export_dpo_dataset.py  # Phase 22B: DPO preference data export
│   ├── run_nlp_sentiment.py   # NLP sentiment backfill script
│   ├── scrape_reviews.py      # Review scraper
│   └── requirements.txt
├── /web                        # Next.js frontend
│   ├── /app                   # App Router pages
│   │   ├── /(app)            # Authenticated pages (dashboard, wardrobe, etc.)
│   │   └── /(auth)           # Login/signup
│   ├── /components            # React components
│   │   ├── OutfitBuilder.tsx  # Outfit recommendation UI
│   │   ├── ProductDetailDrawer.tsx  # Product detail + RLHF telemetry
│   │   ├── DynamicInsights.tsx     # Confidence/scoring visualization
│   │   └── ...
│   └── /lib                   # Utility functions, API clients
├── /database                   # SQL migrations (ordered by sprint)
│   ├── schema.sql             # Base schema
│   ├── sprint*.sql            # Incremental migrations
│   └── apply_migrations.sh    # Migration runner
├── /contracts                  # OpenAPI contract artifacts
└── /.github/workflows          # CI/CD pipeline
```

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         USER INTERFACE                              │
│  Next.js App Router ──── Tailwind CSS ──── Supabase Auth           │
│  Dashboard │ Wardrobe │ Outfit Builder │ Category Browse            │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ HTTP / WebSocket
┌──────────────────────────────▼──────────────────────────────────────┐
│                         FASTAPI BACKEND                             │
│                                                                     │
│  /api/experience/outfit-builder  ──► Recommender (LangGraph)       │
│  /api/wardrobe/*                 ──► Garment upload + analysis     │
│  /api/products/*                 ──► Catalog browse + search       │
│  /api/telemetry/interaction      ──► RLHF implicit feedback        │
│                                                                     │
│  Middleware: Auth │ Rate Limiter │ Request Context │ CORS           │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
        ┌──────────────────────┼──────────────────────┐
        ▼                      ▼                      ▼
┌───────────────┐  ┌───────────────────┐  ┌───────────────────────┐
│  Celery + Redis│  │  Supabase (PG +   │  │  External APIs        │
│  Worker        │  │  pgvector + Auth) │  │                       │
│                │  │                   │  │  • Groq (Llama 4)     │
│  • Garment     │  │  • user_wardrobe  │  │  • Google Gemini      │
│    analysis    │  │  • products       │  │  • Live web search    │
│  • Embedding   │  │  • product_sources│  │    (SerpAPI/Brave)    │
│    generation  │  │  • confidence_facts│  │                       │
│  • NLP         │  │  • outfit_rec_log │  └───────────────────────┘
│    sentiment   │  │  • user_outfit_   │
│  • Catalog     │  │    interactions   │
│    landmarks   │  └───────────────────┘
└───────────────┘
```

---

## Core Pipeline: How Recommendations Work

The recommendation engine uses **LangGraph StateGraph** — a directed graph of 5 specialized agent nodes:

### 1. Style Analyst Agent (`_node_style_analyst`)
- Fetches the source garment from `user_wardrobe`
- Reads Gemini Vision landmarks (body type, silhouette, garment geometry)
- Determines target categories (e.g., if source is `tops`, search `bottoms`, `shoes`, `outerwear`)
- Extracts structured strategy: color palette, occasion, style goal, avoid patterns

### 2. Catalog Search Agent (`_node_catalog_search`)
- Performs pgvector `<=>` cosine similarity search using FashionCLIP embeddings
- Applies hard filters: gender, price ceiling, in-stock, category
- **Relaxation loop:** If < 3 candidates found, automatically loosens filters (doubles price window, expands to similar categories). Up to 3 relaxation cycles before stopping

### 3. Fit Validation Agent (`_node_fit_validation`)
- Joins each candidate with `products`, `confidence_facts`, `product_style_attributes`, `product_landmarks`
- Computes deterministic scores: return policy boost, measurement reliability, brand fit, geometry similarity
- Enriches with NLP sentiment scores (`fit_sentiment`, `quality_sentiment`, `comfort_sentiment`)
- Hard-filters candidates failing gender/category constraints

### 4. Stylist Grading Agent (`_node_stylist_grading`)
- Sends top candidates to **Llama 4 Scout 17B** via Groq API
- Each candidate gets: source descriptor + candidate image (Base64) + structured strategy + detailed prompt
- Returns JSON: `{why_this_works, styling_tip, fabric_reason, fit_reason, color_reason, score_percentage}`
- Uses `ThreadPoolExecutor(3)` — grades 3 candidates in parallel per batch

### 5. Build Results Agent (`_node_build_results`)
- Sorts by composite `rerank_score` and takes top N
- Appends deterministic reason cards (Fit, Return Policy, Review Confidence)
- **Phase 22 SFT logging:** Silently persists high-confidence pairs (score ≥ 65) to `outfit_recommendation_log`

### Supervisor Routing
```
Style Analyst → Catalog Search → (< 3 results? → relax & retry) → Fit Validation → Stylist Grading → Build Results → END
```

---

## ML Models & Intelligence Layers

### Gemini Vision (Garment Analysis)
- **Model:** `gemini-2.5-flash` via Google Generative AI API
- **Purpose:** Extracts structured garment attributes from uploaded photos: category, color, fabric, pattern, silhouette, fit type, occasion suitability
- **Output:** JSON stored in `user_wardrobe.landmarks`

### FashionCLIP (Embedding)
- **Model:** `patrickjohncyh/fashion-clip` (512-dim)
- **Purpose:** Generates domain-specific visual embeddings for garments, enabling cosine similarity search across the catalog
- **Storage:** `product_sources.embedding` (pgvector `vector(512)`)

### Llama 4 Scout (Style Reasoning)
- **Model:** `meta-llama/llama-4-scout-17b-16e-instruct` via Groq API
- **Purpose:** Multimodal style evaluation — grades outfit pairings with structured reasoning
- **Output:** `why_this_works`, `styling_tip`, `fabric_reason`, `fit_reason`, `color_reason`, `score_percentage`

### DistilBERT-MNLI (NLP Sentiment)
- **Model:** `typeform/distilbert-base-uncased-mnli` (268MB, downloaded from HuggingFace)
- **Purpose:** Zero-shot classification on review text to extract aspect-based sentiment
- **Axes:** `fit_sentiment`, `quality_sentiment`, `comfort_sentiment` (each 0.0–1.0)
- **Integration:** Scores stored in `confidence_facts`, blended into `_review_confidence_score()` in the recommender

### HRNet-W48 (Optional Landmark Detection)
- **Model:** DeepFashion2-trained HRNet-W48 (if `mmpose` is installed)
- **Purpose:** High-precision garment keypoint detection for geometry-based fit scoring
- **Fallback:** Gemini Vision heuristic landmarks when HRNet is unavailable

---

## Database Schema

### Core Tables
| Table | Purpose |
|---|---|
| `user_wardrobe` | User-uploaded garments with embeddings, landmarks, analysis |
| `products` | Canonical deduplicated product records |
| `product_sources` | Raw catalog items with FashionCLIP embeddings |
| `confidence_facts` | Per-product scoring signals: reviews, returns, NLP sentiment |
| `product_landmarks` | Garment keypoint geometry for fit scoring |
| `product_style_attributes` | Style/fabric/occasion/color theory tags |
| `brand_fit_profiles` | Per-brand fit calibration (runs small/large) |

### ML Pipeline Tables
| Table | Purpose |
|---|---|
| `outfit_recommendation_log` | Auto-logged high-confidence graded pairs (Phase 22 SFT data) |
| `user_outfit_interactions` | RLHF telemetry: save/dismiss/purchase signals (Phase 21) |
| `product_reviews` | Scraped review text for NLP sentiment analysis |

### Infrastructure Tables
| Table | Purpose |
|---|---|
| `scrape_sources` | Scraper configuration and governance |
| `fact_provenance` | Data lineage tracking |
| `jobs` | Async job lifecycle tracking |
| `affiliate_clicks` | Monetization click tracking |

---

## API Endpoints

### Recommendation
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/experience/outfit-builder` | Build outfit recommendations from a wardrobe item |
| `POST` | `/api/experience/for-you` | Personalized feed recommendations |
| `GET` | `/api/experience/category-discover` | Category-based product discovery |

### Wardrobe
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/wardrobe/upload` | Upload a garment photo |
| `GET` | `/api/wardrobe` | List user's wardrobe items |
| `DELETE` | `/api/wardrobe/{item_id}` | Remove a wardrobe item |

### Telemetry
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/telemetry/interaction` | Log user interaction (VIEWED/SAVED/DISMISSED/PURCHASED) |

### Products
| Method | Path | Description |
|---|---|---|
| `GET` | `/api/products` | Browse catalog products |
| `GET` | `/api/products/{id}` | Product detail |

---

## Advanced ML Phases (19–22)

### Phase 19: LangGraph Agentic Orchestration
Refactored the monolithic `find_similar()` method into a 5-node **LangGraph StateGraph**. Each node is a specialized agent (Style Analyst, Catalog Search, Fit Validation, Stylist Grading, Build Results) with a supervisor that automatically relaxes search constraints when results are insufficient. Recommendation success rate improved from ~85% → ~99%.

### Phase 20: NLP Sentiment Analysis
Integrated `typeform/distilbert-base-uncased-mnli` (268MB) for zero-shot review classification. Extracts 3 sentiment axes per product (`fit_sentiment`, `quality_sentiment`, `comfort_sentiment`) and stores them in `confidence_facts`. The recommender's `_review_confidence_score()` blends NLP signals with a ±0.15 boost/penalty — products with "runs small" or "itchy fabric" reviews get penalized even with high star ratings.

### Phase 21: RLHF-Ready Telemetry
Built the implicit feedback collection layer: `user_outfit_interactions` table + `/api/telemetry/interaction` endpoint + frontend instrumentation on Save/Buy actions. Pre-computed reward scores (`SAVED=+2.0`, `PURCHASED=+5.0`, `DISMISSED=-1.0`) are ready for DPO training once 1K+ interactions are collected.

### Phase 22: LoRA Fine-Tuning via Self-Distillation + DPO
Instead of DeepFashion2 (misaligned CV dataset), implemented a two-phase approach:
- **Phase A (Active):** Every recommendation session auto-logs high-confidence Llama-graded pairs to `outfit_recommendation_log`. `export_sft_dataset.py` exports them as chat-format JSONL for LoRA fine-tuning (target: Qwen-2.5-7B via `unsloth`).
- **Phase B (Scaffold):** `export_dpo_dataset.py` has a 1K readiness gate. Once triggered, it builds chosen/rejected pairs from Phase 21 telemetry for DPO alignment.

---

## Setup & Development

### Prerequisites
- Python 3.11+
- Node.js 18+
- Supabase project (PostgreSQL + pgvector)
- Redis instance (Upstash or local)
- API keys: Groq, Google Gemini

### Installation

```bash
# Backend
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Web
cd web
npm install

# Database
cd database
# Apply all migrations in order
SUPABASE_DB_URL=... ./apply_migrations.sh
```

### Running Locally

```bash
# Terminal 1: Backend API
cd backend && source venv/bin/activate
uvicorn api.main:app --reload --port 8000

# Terminal 2: Celery Worker
cd backend && source venv/bin/activate
celery -A worker.tasks worker --loglevel=info

# Terminal 3: Web Frontend
cd web
npm run dev
```

---

## Operational Commands

```bash
# NLP Sentiment backfill
PYTHONPATH=. venv/bin/python run_nlp_sentiment.py --limit 100

# Export SFT training data
PYTHONPATH=. venv/bin/python export_sft_dataset.py --limit 5000 --min-score 65

# Export DPO data (run after 1K+ interactions)
PYTHONPATH=. venv/bin/python export_dpo_dataset.py --min-interactions 1000

# Apply DB migrations
SUPABASE_DB_URL=... database/apply_migrations.sh
```

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `SUPABASE_URL` | ✅ | Supabase project URL |
| `SUPABASE_SERVICE_KEY` | ✅ | Supabase service role key |
| `REDIS_URL` | ✅ | Redis connection string (Upstash `rediss://` or local) |
| `GROQ_API_KEY` | ✅ | Groq API key for Llama 4 Scout |
| `GEMINI_API_KEY` | ✅ | Google Gemini API key |
| `LIVE_WEB_RETRIEVAL_ENABLED` | Optional | Enable live web expansion (`true/false`) |
| `WEB_SEARCH_PROVIDER` | Optional | `serpapi`, `brave`, or `internal_fallback` |
| `SERPAPI_API_KEY` | Optional | SerpAPI key (if provider=serpapi) |
| `BRAVE_SEARCH_API_KEY` | Optional | Brave Search key (if provider=brave) |
| `SENTRY_DSN` | Optional | Sentry error tracking |
| `DEEPFASHION2_HRNET_ENABLED` | Optional | Enable HRNet landmark detection |
