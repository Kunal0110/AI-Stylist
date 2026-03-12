# AI Stylist 🧥✨

**AI-powered outfit recommendation engine** with computer vision, LLM-driven style reasoning, and NLP sentiment analysis.

> Upload a garment → Get styled outfit recommendations with explainable AI reasoning for every match.

## App Walkthrough

### 1. Dashboard — Closet Intelligence
![Dashboard](images/Dashboard.png)
> Your home hub: wardrobe stats, AI-detected wardrobe gaps, and personalized recommendations ranked by style match, fit confidence, and catalog quality.

### 2. Upload & Browse
![Upload & Browse](images/Upload.png)
> Upload any garment photo for AI analysis, or browse 30+ clothing categories. The category search supports live RAG expansion to fetch additional inventory from external brands.

### 3. My Wardrobe
![My Wardrobe](images/wardrobe.png)
> All uploaded garments with their AI-analyzed category and color. Each item is processed by Gemini Vision for attribute extraction and FashionCLIP for embedding generation.

### 4. Outfit Builder — Configure
![Outfit Builder](images/Outfit%20builder.png)
> Select a wardrobe item, set your occasion, budget, and matching intent in natural language. The LangGraph pipeline builds recommendations across complementary categories.

### 5. Recommendations — Pants
![Recommendations - Pants](images/Outfit%20recommendations-1.png)
> AI-ranked pants recommendations with Fit/Style/Catalog confidence badges, personalized size suggestions, and LLM-generated "Why this works" explanations.

### 6. Recommendations — Jeans
![Recommendations - Jeans](images/Outfit%20recommendations-2.png)
> Jeans recommendations showing in-stock signals, return policy badges, and estimated best size sourced from brand size charts and your fit profile measurements.

### 7. Recommendations — Shorts
![Recommendations - Shorts](images/Outfit%20recommendations-3.png)
> Shorts category with color-contrast reasoning — the AI considers the source garment's stripe pattern and recommends complementary solid tones.

### 8. Recommendation Detail — Why This Works
![Recommendation Detail](images/Outfit%20recommendation%20information.png)
> Deep-dive into a recommendation: Stylist Read (Llama 4 Scout reasoning), Fit analysis with confidence %, Occasion & Style tips, and return policy signals.

### 9. Fit Profile — Body Measurements
![Fit Profile](images/Fit%20profile.png)
> Your body measurements power personalized size recommendations. Set ideal fit preferences per category (tops, bottoms, outerwear) and style goals (office, casual, date-night).

---

## How It Works

```
User Photo  ──►  Gemini Vision  ──►  FashionCLIP  ──►  pgvector Search
                 (attribute          (512-dim           (cosine similarity
                  extraction)         embedding)         across catalog)
                                                              │
                                                              ▼
                                   ┌──────────────────────────────────────┐
                                   │  LangGraph Multi-Agent Pipeline     │
                                   │                                      │
                                   │  1. Style Analyst → target categories│
                                   │  2. Catalog Search → pgvector + relax│
                                   │  3. Fit Validation → NLP sentiment  │
                                   │  4. Stylist (Llama 4 Scout) → score │
                                   │  5. Build Results → ranked output   │
                                   └──────────────────┬───────────────────┘
                                                      │
                                                      ▼
                                              Styled Outfit Cards
                                        with explainable AI reasoning
```

---

## Key Features

| Feature | Technology |
|---|---|
| **Garment Analysis** | Gemini 2.5 Flash extracts color, fabric, silhouette, fit type, occasion |
| **Visual Search** | FashionCLIP embeddings + pgvector cosine similarity |
| **Style Reasoning** | Llama 4 Scout 17B grades pairings with "why this works" explanations |
| **NLP Sentiment** | DistilBERT-MNLI extracts fit/quality/comfort from review text |
| **Smart Relaxation** | Auto-loosens search constraints when few candidates are found |
| **RLHF-Ready** | Telemetry captures save/dismiss/purchase for future model alignment |
| **Self-Distillation** | Auto-logs high-confidence pairs for LoRA fine-tuning data |

---

## Tech Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js 14 · TypeScript · Tailwind CSS |
| Backend | FastAPI · Python 3.11 |
| Worker | Celery · Redis |
| Database | Supabase · PostgreSQL 15 · pgvector |
| LLM | Llama 4 Scout 17B (Groq) · Gemini 2.5 Flash |
| NLP | HuggingFace Transformers · DistilBERT-MNLI |
| Embeddings | FashionCLIP (512-dim) |
| Orchestration | LangGraph StateGraph |

---

## Quick Start

### Prerequisites
- Python 3.11+, Node.js 18+
- Supabase project, Redis instance
- API keys: Groq, Google Gemini

### Install

```bash
# Backend
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Frontend
cd web && npm install

# Database migrations
cd database
SUPABASE_DB_URL=<your-db-url> ./apply_migrations.sh
```

### Run

```bash
# Terminal 1: API
cd backend && source venv/bin/activate
uvicorn api.main:app --reload --port 8000

# Terminal 2: Worker
cd backend && source venv/bin/activate
celery -A worker.tasks worker --loglevel=info

# Terminal 3: Frontend
cd web && npm run dev
```

Open **http://localhost:3000** in your browser.

---

## Project Structure

```
├── backend/
│   ├── api/              # FastAPI routes + middleware
│   ├── worker/           # Celery tasks + ML pipeline
│   │   ├── recommender.py   # LangGraph recommendation engine
│   │   ├── nlp_sentiment.py # DistilBERT sentiment analysis
│   │   └── garment_analyzer.py
│   ├── export_sft_dataset.py   # LoRA training data export
│   └── export_dpo_dataset.py   # DPO preference data export
├── web/                  # Next.js frontend
├── database/             # SQL migrations
└── DOCUMENTATION.md      # Full technical documentation
```

---

## Documentation

See **[DOCUMENTATION.md](DOCUMENTATION.md)** for the complete technical reference:
- System architecture & data flow diagrams
- ML model details & integration points
- Database schema reference
- API endpoint documentation
- Advanced ML phases (LangGraph, NLP Sentiment, RLHF, LoRA)
- Environment variables & deployment

---

## License

Proprietary — All Rights Reserved
