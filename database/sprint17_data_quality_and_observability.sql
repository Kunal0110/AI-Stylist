-- Sprint 17: Data quality, taxonomy, and recommendation observability
-- Safe to run multiple times.

-- ---------------------------------------------------------------------------
-- 1) Product label quality fields (gender/category confidence, source, overrides)
-- ---------------------------------------------------------------------------
ALTER TABLE IF EXISTS products
    ADD COLUMN IF NOT EXISTS gender_confidence NUMERIC(5,4),
    ADD COLUMN IF NOT EXISTS gender_source TEXT,
    ADD COLUMN IF NOT EXISTS gender_last_verified_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS gender_override TEXT,
    ADD COLUMN IF NOT EXISTS gender_override_reason TEXT,
    ADD COLUMN IF NOT EXISTS category_confidence NUMERIC(5,4),
    ADD COLUMN IF NOT EXISTS category_source TEXT,
    ADD COLUMN IF NOT EXISTS category_last_verified_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS category_override TEXT,
    ADD COLUMN IF NOT EXISTS category_override_reason TEXT,
    ADD COLUMN IF NOT EXISTS in_stock BOOLEAN,
    ADD COLUMN IF NOT EXISTS availability_updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS normalized_brand TEXT,
    ADD COLUMN IF NOT EXISTS normalized_name TEXT;

ALTER TABLE IF EXISTS affiliate_feed_offers
    ADD COLUMN IF NOT EXISTS gender_confidence NUMERIC(5,4),
    ADD COLUMN IF NOT EXISTS gender_source TEXT,
    ADD COLUMN IF NOT EXISTS category_confidence NUMERIC(5,4),
    ADD COLUMN IF NOT EXISTS category_source TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'products_gender_allowed_values'
    ) THEN
        ALTER TABLE products
        ADD CONSTRAINT products_gender_allowed_values
        CHECK (gender IS NULL OR lower(gender) IN ('male','female','unisex','unknown')) NOT VALID;
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'products_gender_override_allowed_values'
    ) THEN
        ALTER TABLE products
        ADD CONSTRAINT products_gender_override_allowed_values
        CHECK (gender_override IS NULL OR lower(gender_override) IN ('male','female','unisex','unknown')) NOT VALID;
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'affiliate_feed_offers_gender_allowed_values'
    ) THEN
        ALTER TABLE affiliate_feed_offers
        ADD CONSTRAINT affiliate_feed_offers_gender_allowed_values
        CHECK (gender IS NULL OR lower(gender) IN ('male','female','unisex','unknown')) NOT VALID;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_products_gender_category_brand
    ON products(gender, category, brand);
CREATE INDEX IF NOT EXISTS idx_products_gender_category_price
    ON products(gender, category, price);

-- Effective-label indexes (useful once backend prefers overrides)
CREATE INDEX IF NOT EXISTS idx_products_effective_gender_category_brand
    ON products ((COALESCE(NULLIF(lower(gender_override), ''), lower(gender), 'unknown')), (COALESCE(category_override, category)), brand);
CREATE INDEX IF NOT EXISTS idx_products_effective_gender_category_price
    ON products ((COALESCE(NULLIF(lower(gender_override), ''), lower(gender), 'unknown')), (COALESCE(category_override, category)), price);

CREATE INDEX IF NOT EXISTS idx_products_normalized_brand ON products(normalized_brand);
CREATE INDEX IF NOT EXISTS idx_products_normalized_name ON products(normalized_name);
CREATE INDEX IF NOT EXISTS idx_products_search_fts
    ON products
    USING GIN (
        to_tsvector(
            'simple',
            COALESCE(normalized_name, name, '')
            || ' ' || COALESCE(normalized_brand, brand, '')
            || ' ' || COALESCE(category, '')
            || ' ' || COALESCE(description, '')
        )
    );

-- ---------------------------------------------------------------------------
-- 2) Taxonomy normalization tables
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS taxonomy_categories (
    code TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    parent_code TEXT REFERENCES taxonomy_categories(code) ON DELETE SET NULL,
    category_group TEXT,
    is_selectable BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS taxonomy_aliases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    alias TEXT NOT NULL,
    canonical_code TEXT NOT NULL REFERENCES taxonomy_categories(code) ON DELETE CASCADE,
    source TEXT NOT NULL DEFAULT 'manual',
    confidence NUMERIC(5,4),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_taxonomy_aliases_alias_lower
    ON taxonomy_aliases (lower(alias));
CREATE INDEX IF NOT EXISTS idx_taxonomy_aliases_canonical_code
    ON taxonomy_aliases(canonical_code);

-- Seed a minimal canonical taxonomy used across retrieval/reranking.
INSERT INTO taxonomy_categories (code, display_name, parent_code, category_group, sort_order)
VALUES
    ('tops', 'Tops', NULL, 'apparel', 10),
    ('tshirts', 'T-Shirts', 'tops', 'apparel', 11),
    ('shirts', 'Shirts', 'tops', 'apparel', 12),
    ('polos', 'Polos', 'tops', 'apparel', 13),
    ('sweaters', 'Sweaters', 'tops', 'apparel', 14),
    ('hoodies', 'Hoodies & Sweatshirts', 'tops', 'apparel', 15),
    ('bottoms', 'Bottoms', NULL, 'apparel', 20),
    ('pants', 'Pants', 'bottoms', 'apparel', 21),
    ('jeans', 'Jeans', 'bottoms', 'apparel', 22),
    ('chinos', 'Chinos', 'bottoms', 'apparel', 23),
    ('shorts', 'Shorts', 'bottoms', 'apparel', 24),
    ('skirts', 'Skirts', 'bottoms', 'apparel', 25),
    ('outerwear', 'Outerwear', NULL, 'apparel', 30),
    ('jackets', 'Jackets', 'outerwear', 'apparel', 31),
    ('coats', 'Coats', 'outerwear', 'apparel', 32),
    ('blazers', 'Blazers', 'outerwear', 'apparel', 33),
    ('dresses', 'Dresses', NULL, 'apparel', 40),
    ('onepieces', 'One-Pieces', NULL, 'apparel', 41),
    ('jumpsuits', 'Jumpsuits', 'onepieces', 'apparel', 42),
    ('rompers', 'Rompers', 'onepieces', 'apparel', 43),
    ('activewear', 'Activewear', NULL, 'apparel', 50),
    ('swimwear', 'Swimwear', NULL, 'apparel', 51),
    ('sleepwear', 'Sleepwear', NULL, 'apparel', 52),
    ('underwear', 'Underwear', NULL, 'apparel', 53),
    ('shoes', 'Shoes', NULL, 'footwear', 60),
    ('sneakers', 'Sneakers', 'shoes', 'footwear', 61),
    ('boots', 'Boots', 'shoes', 'footwear', 62),
    ('sandals', 'Sandals', 'shoes', 'footwear', 63),
    ('accessories', 'Accessories', NULL, 'accessories', 70),
    ('bags', 'Bags', 'accessories', 'accessories', 71),
    ('belts', 'Belts', 'accessories', 'accessories', 72),
    ('hats', 'Hats', 'accessories', 'accessories', 73),
    ('socks', 'Socks', 'accessories', 'accessories', 74)
ON CONFLICT (code) DO NOTHING;

INSERT INTO taxonomy_aliases (alias, canonical_code, source, confidence)
VALUES
    ('tee', 'tshirts', 'seed', 1.0000),
    ('tees', 'tshirts', 'seed', 1.0000),
    ('t-shirt', 'tshirts', 'seed', 1.0000),
    ('t-shirts', 'tshirts', 'seed', 1.0000),
    ('shirt', 'shirts', 'seed', 1.0000),
    ('button-down', 'shirts', 'seed', 0.9500),
    ('trousers', 'pants', 'seed', 1.0000),
    ('pant', 'pants', 'seed', 1.0000),
    ('joggers', 'pants', 'seed', 0.9000),
    ('sweatpants', 'pants', 'seed', 0.9000),
    ('denim', 'jeans', 'seed', 0.9000),
    ('sneaker', 'sneakers', 'seed', 1.0000),
    ('trainers', 'sneakers', 'seed', 0.9000)
ON CONFLICT DO NOTHING;

-- ---------------------------------------------------------------------------
-- 3) Manual label overrides (fast truth fixes)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product_label_overrides (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    override_value TEXT NOT NULL,
    reason TEXT,
    created_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'product_label_overrides_field_allowed'
    ) THEN
        ALTER TABLE product_label_overrides
        ADD CONSTRAINT product_label_overrides_field_allowed
        CHECK (field_name IN ('gender','category','pattern','fit_type','style_cues')) NOT VALID;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_product_label_overrides_product
    ON product_label_overrides(product_id, field_name, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_product_label_overrides_active
    ON product_label_overrides(product_id, field_name)
    WHERE is_active = TRUE;

-- ---------------------------------------------------------------------------
-- 4) Classification facts (auditable model/heuristic outputs)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS product_classification_facts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    fact_type TEXT NOT NULL,
    value TEXT,
    value_jsonb JSONB,
    confidence NUMERIC(5,4),
    source TEXT NOT NULL,
    model_name TEXT,
    model_version TEXT,
    pipeline_version TEXT,
    is_current BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'product_classification_facts_fact_type_allowed'
    ) THEN
        ALTER TABLE product_classification_facts
        ADD CONSTRAINT product_classification_facts_fact_type_allowed
        CHECK (fact_type IN ('gender','category','pattern','fit_vibe','style_cues','occasion','color_palette','fabric')) NOT VALID;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_product_classification_facts_product_type
    ON product_classification_facts(product_id, fact_type, computed_at DESC);
CREATE INDEX IF NOT EXISTS idx_product_classification_facts_current
    ON product_classification_facts(product_id, fact_type)
    WHERE is_current = TRUE;
CREATE INDEX IF NOT EXISTS idx_product_classification_facts_value
    ON product_classification_facts(fact_type, value);

-- ---------------------------------------------------------------------------
-- 5) Recommendation observability (request + candidate logging)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS recommendation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    flow TEXT NOT NULL DEFAULT 'wardrobe',
    status TEXT NOT NULL DEFAULT 'completed',
    base_wardrobe_item_id UUID REFERENCES user_wardrobe(id) ON DELETE SET NULL,
    base_product_id UUID REFERENCES products(id) ON DELETE SET NULL,
    base_item_category TEXT,
    requested_prompt TEXT,
    parsed_intent JSONB DEFAULT '{}'::jsonb,
    user_gender_scope TEXT[] DEFAULT '{}'::text[],
    target_category TEXT,
    occasion TEXT,
    max_price NUMERIC(10,2),
    compatibility_mode BOOLEAN NOT NULL DEFAULT FALSE,
    strict_gender BOOLEAN NOT NULL DEFAULT FALSE,
    strict_category BOOLEAN NOT NULL DEFAULT FALSE,
    retrieval_metadata JSONB DEFAULT '{}'::jsonb,
    ranker_version TEXT,
    intent_model TEXT,
    intent_model_version TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_recommendation_runs_user_created
    ON recommendation_runs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recommendation_runs_flow_created
    ON recommendation_runs(flow, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recommendation_runs_base_wardrobe
    ON recommendation_runs(base_wardrobe_item_id);

ALTER TABLE recommendation_runs ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'recommendation_runs'
          AND policyname = 'recommendation_runs_own_all'
    ) THEN
        CREATE POLICY recommendation_runs_own_all
        ON recommendation_runs FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS recommendation_candidates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES recommendation_runs(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    stage TEXT NOT NULL DEFAULT 'retrieved',
    candidate_rank INTEGER,
    product_id UUID REFERENCES products(id) ON DELETE SET NULL,
    source_id UUID,
    source_type TEXT,
    source_url TEXT,
    candidate_name TEXT,
    candidate_brand TEXT,
    candidate_category TEXT,
    candidate_gender TEXT,
    filtered_out BOOLEAN NOT NULL DEFAULT FALSE,
    rejection_reasons JSONB DEFAULT '[]'::jsonb,
    score_total NUMERIC(12,6),
    score_breakdown JSONB DEFAULT '{}'::jsonb,
    reasons JSONB DEFAULT '[]'::jsonb,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_recommendation_candidates_run_stage_rank
    ON recommendation_candidates(run_id, stage, candidate_rank);
CREATE INDEX IF NOT EXISTS idx_recommendation_candidates_user_created
    ON recommendation_candidates(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_recommendation_candidates_product
    ON recommendation_candidates(product_id);
CREATE INDEX IF NOT EXISTS idx_recommendation_candidates_filtered
    ON recommendation_candidates(run_id, filtered_out);

ALTER TABLE recommendation_candidates ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'recommendation_candidates'
          AND policyname = 'recommendation_candidates_own_all'
    ) THEN
        CREATE POLICY recommendation_candidates_own_all
        ON recommendation_candidates FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 6) Fit intelligence feedback/history (versioned measurements + avatar + outcomes)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_measurements_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_measurement_id UUID REFERENCES user_measurements(id) ON DELETE SET NULL,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    snapshot JSONB NOT NULL,
    source TEXT,
    confidence NUMERIC(5,4),
    change_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_measurements_history_user_created
    ON user_measurements_history(user_id, created_at DESC);

ALTER TABLE user_measurements_history ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'user_measurements_history'
          AND policyname = 'user_measurements_history_own_all'
    ) THEN
        CREATE POLICY user_measurements_history_own_all
        ON user_measurements_history FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

CREATE OR REPLACE FUNCTION public.capture_user_measurements_history()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO public.user_measurements_history (
        user_measurement_id,
        user_id,
        snapshot,
        source,
        confidence,
        change_reason
    )
    VALUES (
        NEW.id,
        NEW.user_id,
        jsonb_build_object(
            'height', NEW.height,
            'weight', NEW.weight,
            'chest', NEW.chest,
            'waist', NEW.waist,
            'hips', NEW.hips,
            'inseam', NEW.inseam,
            'shoulder_width', NEW.shoulder_width,
            'photo_url', NEW.photo_url
        ),
        NEW.source,
        NEW.confidence,
        CASE WHEN TG_OP = 'INSERT' THEN 'insert' ELSE 'update' END
    );
    RETURN NEW;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_trigger t
        JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE t.tgname = 'trg_capture_user_measurements_history'
          AND n.nspname = 'public'
          AND c.relname = 'user_measurements'
          AND NOT t.tgisinternal
    ) THEN
        CREATE TRIGGER trg_capture_user_measurements_history
        AFTER INSERT OR UPDATE ON public.user_measurements
        FOR EACH ROW
        EXECUTE FUNCTION public.capture_user_measurements_history();
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS user_body_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    profile JSONB NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    confidence NUMERIC(5,4),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_user_body_profiles_user_created
    ON user_body_profiles(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_user_body_profiles_active
    ON user_body_profiles(user_id)
    WHERE is_active = TRUE;

ALTER TABLE user_body_profiles ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'user_body_profiles'
          AND policyname = 'user_body_profiles_own_all'
    ) THEN
        CREATE POLICY user_body_profiles_own_all
        ON user_body_profiles FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

ALTER TABLE IF EXISTS user_fit_feedback
    ADD COLUMN IF NOT EXISTS too_tight_areas TEXT[] DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS too_loose_areas TEXT[] DEFAULT '{}'::text[],
    ADD COLUMN IF NOT EXISTS kept_or_returned TEXT,
    ADD COLUMN IF NOT EXISTS occasion_used TEXT,
    ADD COLUMN IF NOT EXISTS recommendation_run_id UUID REFERENCES recommendation_runs(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS recommendation_candidate_id UUID REFERENCES recommendation_candidates(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS feedback_notes TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'user_fit_feedback_kept_or_returned_allowed'
    ) THEN
        ALTER TABLE user_fit_feedback
        ADD CONSTRAINT user_fit_feedback_kept_or_returned_allowed
        CHECK (kept_or_returned IS NULL OR kept_or_returned IN ('kept','returned','unknown')) NOT VALID;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_user_fit_feedback_run
    ON user_fit_feedback(recommendation_run_id);
CREATE INDEX IF NOT EXISTS idx_user_fit_feedback_candidate
    ON user_fit_feedback(recommendation_candidate_id);

-- ---------------------------------------------------------------------------
-- 7) Catalog ingest reliability and historical tracking
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS catalog_ingest_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_kind TEXT NOT NULL,
    source_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    triggered_by_user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    request_id TEXT,
    items_seen INTEGER NOT NULL DEFAULT 0,
    items_inserted INTEGER NOT NULL DEFAULT 0,
    items_updated INTEGER NOT NULL DEFAULT 0,
    items_skipped INTEGER NOT NULL DEFAULT 0,
    items_errored INTEGER NOT NULL DEFAULT 0,
    error_summary JSONB DEFAULT '{}'::jsonb,
    metadata JSONB DEFAULT '{}'::jsonb,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_catalog_ingest_runs_source_time
    ON catalog_ingest_runs(source_kind, source_name, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_catalog_ingest_runs_status_time
    ON catalog_ingest_runs(status, created_at DESC);

CREATE TABLE IF NOT EXISTS product_price_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id UUID REFERENCES product_variants(id) ON DELETE CASCADE,
    source TEXT,
    source_url TEXT,
    price NUMERIC(10,2) NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_product_price_history_product_time
    ON product_price_history(product_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_product_price_history_variant_time
    ON product_price_history(variant_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS product_availability_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id UUID REFERENCES product_variants(id) ON DELETE CASCADE,
    source TEXT,
    source_url TEXT,
    in_stock BOOLEAN,
    availability_status TEXT,
    sizes_in_stock TEXT[],
    observed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_product_availability_history_product_time
    ON product_availability_history(product_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS idx_product_availability_history_variant_time
    ON product_availability_history(variant_id, observed_at DESC);

-- ---------------------------------------------------------------------------
-- 8) Helpful comments for new columns/tables
-- ---------------------------------------------------------------------------
COMMENT ON COLUMN products.gender_confidence IS
    'Confidence that products.gender is correct, typically from classification/heuristics ensemble.';
COMMENT ON COLUMN products.gender_source IS
    'Source of products.gender label, e.g. retailer_feed, llm_text, name_heuristic, manual_override.';
COMMENT ON COLUMN products.gender_override IS
    'Manual/admin override used when source gender is incorrect.';
COMMENT ON COLUMN products.category_override IS
    'Manual/admin override for canonical category label.';
COMMENT ON TABLE product_classification_facts IS
    'Auditable model/heuristic classification outputs for product attributes (gender/category/pattern/style/etc).';
COMMENT ON TABLE recommendation_runs IS
    'Observability log for recommendation requests, parsed intent, and hard-filter flags.';
COMMENT ON TABLE recommendation_candidates IS
    'Per-run candidate logging including filter rejection reasons and score breakdowns.';
