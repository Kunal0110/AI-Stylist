-- Sprint 7 Migration: Review Analysis Tables
-- Run in Supabase SQL Editor

-- =============================================================================
-- PRODUCT REVIEWS STAGING TABLE (PII-free, 30-day retention)
-- =============================================================================

-- If product_reviews was already created by product_reviews_schema.sql,
-- ADD the sprint7-specific columns that may be missing.
ALTER TABLE product_reviews
    ADD COLUMN IF NOT EXISTS absa_result JSONB,
    ADD COLUMN IF NOT EXISTS absa_model_version TEXT,
    ADD COLUMN IF NOT EXISTS analyzed_at TIMESTAMP,
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP NOT NULL DEFAULT NOW() + INTERVAL '30 days';

CREATE TABLE IF NOT EXISTS product_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_source_id UUID REFERENCES product_sources(id) ON DELETE CASCADE,

    -- Review content (no names, emails, or personal identifiers)
    review_text TEXT NOT NULL,
    rating SMALLINT CHECK (rating BETWEEN 1 AND 5),
    verified BOOLEAN DEFAULT false,
    helpful_count INTEGER DEFAULT 0,

    -- Rule-based fit flags (extracted by scraper)
    runs_small BOOLEAN,
    runs_large BOOLEAN,
    true_to_size BOOLEAN,
    tight_chest BOOLEAN,
    tight_shoulders BOOLEAN,
    tight_waist BOOLEAN,
    tight_hips BOOLEAN,
    loose_chest BOOLEAN,
    loose_waist BOOLEAN,
    loose_hips BOOLEAN,
    too_short BOOLEAN,
    too_long BOOLEAN,
    size_up BOOLEAN,
    size_down BOOLEAN,
    stretchy BOOLEAN,
    stiff BOOLEAN,

    -- ABSA result (filled by worker after DeBERTa-v3 analysis)
    absa_result JSONB,
    absa_model_version TEXT,
    analyzed_at TIMESTAMP,

    -- Retention: auto-expire after 30 days (enforce via cron or worker)
    scraped_at TIMESTAMP NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL DEFAULT NOW() + INTERVAL '30 days',

    UNIQUE(product_source_id, review_text)
);

CREATE INDEX IF NOT EXISTS idx_product_reviews_source ON product_reviews(product_source_id);
CREATE INDEX IF NOT EXISTS idx_product_reviews_expires ON product_reviews(expires_at);
CREATE INDEX IF NOT EXISTS idx_product_reviews_analyzed ON product_reviews(analyzed_at) WHERE analyzed_at IS NULL;

-- =============================================================================
-- RETENTION ENFORCEMENT (delete expired reviews)
-- =============================================================================
-- Run manually or via pg_cron:
-- DELETE FROM product_reviews WHERE expires_at < NOW();

-- =============================================================================
-- VERIFY: No PII columns exist in product_reviews
-- =============================================================================
-- SELECT column_name FROM information_schema.columns
-- WHERE table_name = 'product_reviews'
-- AND column_name IN ('email', 'name', 'username', 'author', 'phone');
-- Should return 0 rows.
