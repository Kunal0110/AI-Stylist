-- Sprint 12: Category intent cache for LLM/taxonomy hybrid classification.

CREATE TABLE IF NOT EXISTS category_intent_cache (
    query_key TEXT PRIMARY KEY,
    canonical TEXT NOT NULL,
    confidence DECIMAL(4,3) NOT NULL DEFAULT 0.800,
    metadata JSONB,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_category_intent_cache_canonical
    ON category_intent_cache(canonical);

