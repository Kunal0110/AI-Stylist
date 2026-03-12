-- Sprint 13: Foundation Completion Migration
-- Closes remaining sprint/gap checklist schema + policy items.
-- Safe to run multiple times.

-- -----------------------------------------------------------------------------
-- 0) Core missing catalog tables
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product_variants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    sku TEXT,
    size TEXT,
    color TEXT,
    price DECIMAL(10,2),
    currency TEXT DEFAULT 'USD',
    in_stock BOOLEAN DEFAULT TRUE,
    attributes JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(product_id, sku, size, color)
);

CREATE INDEX IF NOT EXISTS idx_product_variants_product ON product_variants(product_id);

CREATE TABLE IF NOT EXISTS variant_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    variant_id UUID NOT NULL REFERENCES product_variants(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    raw_data JSONB NOT NULL,
    scraped_at TIMESTAMP NOT NULL DEFAULT NOW(),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(source, canonical_url)
);

CREATE INDEX IF NOT EXISTS idx_variant_sources_variant ON variant_sources(variant_id);

-- -----------------------------------------------------------------------------
-- 1) Model/pipeline governance
-- -----------------------------------------------------------------------------
ALTER TABLE product_sources
    ADD COLUMN IF NOT EXISTS normalized_model_version TEXT,
    ADD COLUMN IF NOT EXISTS embedding_model_version TEXT,
    ADD COLUMN IF NOT EXISTS embedding_pipeline_version TEXT,
    ADD COLUMN IF NOT EXISTS pipeline_version TEXT,
    ADD COLUMN IF NOT EXISTS embedding_computed_at TIMESTAMP;

ALTER TABLE fact_provenance
    ADD COLUMN IF NOT EXISTS pipeline_version TEXT;

ALTER TABLE confidence_facts
    ADD COLUMN IF NOT EXISTS dependency_metadata JSONB DEFAULT '{}'::jsonb;

-- -----------------------------------------------------------------------------
-- 2) Scrape policy/tripwire controls
-- -----------------------------------------------------------------------------
ALTER TABLE scrape_sources
    ADD COLUMN IF NOT EXISTS max_error_rate DECIMAL(4,3) DEFAULT 0.200,
    ADD COLUMN IF NOT EXISTS tripwire_enabled BOOLEAN DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS disabled_reason TEXT,
    ADD COLUMN IF NOT EXISTS consecutive_error_limit INTEGER DEFAULT 5;

-- -----------------------------------------------------------------------------
-- 3) Jobs contract metadata
-- -----------------------------------------------------------------------------
ALTER TABLE jobs
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS error_code TEXT,
    ADD COLUMN IF NOT EXISTS error_message TEXT;

-- -----------------------------------------------------------------------------
-- 4) Wardrobe/private deletion metadata
-- -----------------------------------------------------------------------------
ALTER TABLE user_wardrobe
    ADD COLUMN IF NOT EXISTS error_code TEXT,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP;

-- -----------------------------------------------------------------------------
-- 5) Return policy confidence/versioning
-- -----------------------------------------------------------------------------
ALTER TABLE return_policies
    ADD COLUMN IF NOT EXISTS confidence_score DECIMAL(3,2) DEFAULT 1.00;

-- -----------------------------------------------------------------------------
-- 6) Products RLS posture (public select; writes via service role)
-- -----------------------------------------------------------------------------
ALTER TABLE products ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'products' AND policyname = 'Public can read products'
    ) THEN
        CREATE POLICY "Public can read products"
            ON products FOR SELECT
            USING (TRUE);
    END IF;
END;
$$;

-- -----------------------------------------------------------------------------
-- 7) Storage bucket for VTON outputs + private access
-- -----------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public)
VALUES ('tryon_private', 'tryon_private', FALSE)
ON CONFLICT (id) DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'storage' AND tablename = 'objects'
          AND policyname = 'Users can upload own tryon outputs'
    ) THEN
        CREATE POLICY "Users can upload own tryon outputs"
            ON storage.objects FOR INSERT
            WITH CHECK (
                bucket_id = 'tryon_private'
                AND auth.uid()::text = (storage.foldername(name))[1]
            );
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'storage' AND tablename = 'objects'
          AND policyname = 'Users can view own tryon outputs'
    ) THEN
        CREATE POLICY "Users can view own tryon outputs"
            ON storage.objects FOR SELECT
            USING (
                bucket_id = 'tryon_private'
                AND auth.uid()::text = (storage.foldername(name))[1]
            );
    END IF;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'storage' AND tablename = 'objects'
          AND policyname = 'Users can delete own tryon outputs'
    ) THEN
        CREATE POLICY "Users can delete own tryon outputs"
            ON storage.objects FOR DELETE
            USING (
                bucket_id = 'tryon_private'
                AND auth.uid()::text = (storage.foldername(name))[1]
            );
    END IF;
END;
$$;

-- -----------------------------------------------------------------------------
-- 8) VTON webhook/idempotency observability
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vton_webhook_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider TEXT NOT NULL DEFAULT 'replicate',
    provider_job_id TEXT,
    status TEXT,
    signature_valid BOOLEAN,
    payload_hash TEXT NOT NULL,
    payload JSONB NOT NULL,
    received_at TIMESTAMP NOT NULL DEFAULT NOW(),
    UNIQUE(provider, payload_hash)
);

CREATE INDEX IF NOT EXISTS idx_vton_webhook_events_provider_job
    ON vton_webhook_events(provider, provider_job_id);

ALTER TABLE vton_runs
    ADD COLUMN IF NOT EXISTS latency_ms INTEGER,
    ADD COLUMN IF NOT EXISTS cost_estimate_usd DECIMAL(8,6) DEFAULT 0,
    ADD COLUMN IF NOT EXISTS webhook_received_at TIMESTAMP;

-- -----------------------------------------------------------------------------
-- 9) Identity regression fixture table (for CI/test harness)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS identity_regression_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_name TEXT NOT NULL UNIQUE,
    input_rows JSONB NOT NULL,
    expected_clusters JSONB NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 10) Optional privacy workflow placeholders
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS data_export_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending',
    requested_at TIMESTAMP NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMP,
    metadata JSONB DEFAULT '{}'::jsonb
);

ALTER TABLE data_export_requests ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'data_export_requests' AND policyname = 'Users manage own export requests'
    ) THEN
        CREATE POLICY "Users manage own export requests"
            ON data_export_requests FOR ALL
            USING (auth.uid() = user_id)
            WITH CHECK (auth.uid() = user_id);
    END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS idx_data_export_requests_user ON data_export_requests(user_id, requested_at DESC);

-- -----------------------------------------------------------------------------
-- 11) Helpful indexes for deletion/privacy operations
-- -----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_user_wardrobe_deleted_at ON user_wardrobe(user_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_product_sources_image_hash ON product_sources(image_hash);

-- -----------------------------------------------------------------------------
-- 12) Review ABSA compatibility columns
-- -----------------------------------------------------------------------------
ALTER TABLE IF EXISTS product_reviews
    ADD COLUMN IF NOT EXISTS absa_result JSONB,
    ADD COLUMN IF NOT EXISTS absa_model_version TEXT,
    ADD COLUMN IF NOT EXISTS analyzed_at TIMESTAMP;
