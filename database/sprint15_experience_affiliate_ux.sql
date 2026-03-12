-- Sprint 15: Closet-first experience + affiliate ingestion scaffolding

-- ---------------------------------------------------------------------------
-- User fit profiles (preferences + avatar placeholder)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_fit_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    preferred_fit_tops TEXT DEFAULT 'regular',
    preferred_fit_bottoms TEXT DEFAULT 'regular',
    preferred_fit_outerwear TEXT DEFAULT 'regular',
    ideal_fit JSONB DEFAULT '{}'::jsonb,
    fit_goals JSONB DEFAULT '[]'::jsonb,
    occasion_focus JSONB DEFAULT '[]'::jsonb,
    avatar_profile JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id)
);

CREATE INDEX IF NOT EXISTS idx_user_fit_profiles_user_id ON user_fit_profiles(user_id);

ALTER TABLE user_fit_profiles ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'user_fit_profiles'
          AND policyname = 'user_fit_profiles_own_all'
    ) THEN
        CREATE POLICY user_fit_profiles_own_all
        ON user_fit_profiles FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Recent views (personalization seed)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_recent_views (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    product_id UUID REFERENCES products(id) ON DELETE SET NULL,
    viewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_user_recent_views_user_time ON user_recent_views(user_id, viewed_at DESC);
CREATE INDEX IF NOT EXISTS idx_user_recent_views_product ON user_recent_views(product_id);

ALTER TABLE user_recent_views ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'user_recent_views'
          AND policyname = 'user_recent_views_own_all'
    ) THEN
        CREATE POLICY user_recent_views_own_all
        ON user_recent_views FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Affiliate network/application status
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS affiliate_network_accounts (
    network TEXT PRIMARY KEY,
    applied BOOLEAN NOT NULL DEFAULT FALSE,
    approved BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL DEFAULT 'pending',
    notes TEXT,
    retailer_count INTEGER NOT NULL DEFAULT 0,
    last_sync_at TIMESTAMPTZ,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE affiliate_network_accounts ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'affiliate_network_accounts'
          AND policyname = 'affiliate_network_accounts_read_auth'
    ) THEN
        CREATE POLICY affiliate_network_accounts_read_auth
        ON affiliate_network_accounts FOR SELECT
        USING (auth.role() = 'authenticated');
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Affiliate import jobs
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS affiliate_import_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    network TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    source_url TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_affiliate_import_jobs_user ON affiliate_import_jobs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_affiliate_import_jobs_network ON affiliate_import_jobs(network, created_at DESC);

ALTER TABLE affiliate_import_jobs ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'affiliate_import_jobs'
          AND policyname = 'affiliate_import_jobs_own_all'
    ) THEN
        CREATE POLICY affiliate_import_jobs_own_all
        ON affiliate_import_jobs FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Affiliate feed offers (normalized cache / manual seed)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS affiliate_feed_offers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    network TEXT NOT NULL,
    retailer TEXT NOT NULL,
    external_sku TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT,
    gender TEXT,
    price NUMERIC(10,2),
    currency TEXT DEFAULT 'USD',
    image_url TEXT,
    product_url TEXT,
    description TEXT,
    commission_rate NUMERIC(6,3),
    status TEXT NOT NULL DEFAULT 'active',
    source_label TEXT,
    raw_payload JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_affiliate_feed_offers_network_retailer_sku
    ON affiliate_feed_offers(network, retailer, external_sku);
CREATE INDEX IF NOT EXISTS idx_affiliate_feed_offers_network ON affiliate_feed_offers(network, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_affiliate_feed_offers_retailer ON affiliate_feed_offers(retailer, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_affiliate_feed_offers_category ON affiliate_feed_offers(category);

ALTER TABLE affiliate_feed_offers ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'affiliate_feed_offers'
          AND policyname = 'affiliate_feed_offers_read_auth'
    ) THEN
        CREATE POLICY affiliate_feed_offers_read_auth
        ON affiliate_feed_offers FOR SELECT
        USING (auth.role() = 'authenticated');
    END IF;
END $$;

