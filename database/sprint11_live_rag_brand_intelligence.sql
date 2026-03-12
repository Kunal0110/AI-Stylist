-- Sprint 11: Live RAG + Brand Intelligence Support
-- Run in Supabase SQL Editor

-- -----------------------------------------------------------------------------
-- Brand fit/fabric intelligence priors
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS brand_fit_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    brand TEXT NOT NULL,
    category TEXT DEFAULT 'apparel',
    fit_confidence DECIMAL(3,2) DEFAULT 0.60, -- 0.0 - 1.0
    fit_note TEXT,
    fabric_notes JSONB DEFAULT '{}'::jsonb,
    sizing_behavior TEXT, -- runs_small | true_to_size | runs_large
    source TEXT DEFAULT 'curated',
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(brand, category)
);

CREATE INDEX IF NOT EXISTS idx_brand_fit_profiles_brand ON brand_fit_profiles(brand);

-- -----------------------------------------------------------------------------
-- Live web candidate cache for low-latency recommendation expansion
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS web_candidate_cache (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cache_key TEXT NOT NULL UNIQUE,
    candidates JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMP DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_web_candidate_cache_expires ON web_candidate_cache(expires_at);

-- Optional cleanup helper (run daily):
-- DELETE FROM web_candidate_cache WHERE expires_at < NOW();

-- -----------------------------------------------------------------------------
-- Seed examples (safe upserts)
-- -----------------------------------------------------------------------------
INSERT INTO brand_fit_profiles (brand, category, fit_confidence, fit_note, sizing_behavior, source)
VALUES
  ('zara', 'tops', 0.62, 'Zara tops often run slim in shoulders; size up for relaxed fit.', 'runs_small', 'curated'),
  ('zara', 'bottoms', 0.58, 'Zara bottoms can be narrow at waist; check inseam chart.', 'runs_small', 'curated'),
  ('uniqlo', 'tops', 0.78, 'Uniqlo tops are generally true-to-size for regular fit.', 'true_to_size', 'curated'),
  ('everlane', 'tops', 0.74, 'Everlane tops tend toward true-to-size with cleaner silhouette.', 'true_to_size', 'curated')
ON CONFLICT (brand, category) DO UPDATE
SET fit_confidence = EXCLUDED.fit_confidence,
    fit_note = EXCLUDED.fit_note,
    sizing_behavior = EXCLUDED.sizing_behavior,
    source = EXCLUDED.source,
    updated_at = NOW();

