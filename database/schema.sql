-- AI Stylist - Complete Database Schema
-- Run this in Supabase SQL Editor: https://supabase.com/dashboard/project/_/sql

-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- =============================================================================
-- SCRAPING & PRODUCT PIPELINE TABLES
-- =============================================================================

-- Table 1: Scraper configuration
CREATE TABLE scrape_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    domain TEXT NOT NULL UNIQUE,
    enabled BOOLEAN DEFAULT true,
    rate_limit DECIMAL(3,1) DEFAULT 1.5,
    allowed_paths TEXT[],
    blocked_paths TEXT[],
    user_agent TEXT DEFAULT 'Mozilla/5.0 (compatible; AIStylistBot/1.0)',
    last_scrape_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

-- Table 2: Raw scraped data (quarantine zone)
CREATE TABLE product_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source TEXT NOT NULL,
    canonical_url TEXT NOT NULL,
    raw_data JSONB NOT NULL,
    
    -- Normalized fields (populated after processing)
    normalized_title TEXT,
    normalized_color TEXT,
    normalized_price DECIMAL(10,2),
    normalized_currency TEXT DEFAULT 'USD',
    image_urls TEXT[],
    image_hash TEXT,
    
    -- Visual search
    embedding VECTOR(512),
    
    -- Linkage to golden record
    product_id UUID,
    
    -- Metadata
    scraped_at TIMESTAMP NOT NULL,
    processed_at TIMESTAMP,
    model_version TEXT,
    
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(source, canonical_url)
);

CREATE INDEX idx_product_sources_product_id ON product_sources(product_id);
CREATE INDEX idx_product_sources_embedding ON product_sources USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- Table 3: Golden records (truth)
CREATE TABLE products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    gtin TEXT,
    style_code TEXT,
    brand TEXT NOT NULL,
    category TEXT NOT NULL,
    gender TEXT,
    
    name TEXT NOT NULL,
    description TEXT,
    primary_image_url TEXT,
    images TEXT[],
    
    price DECIMAL(10,2),
    currency TEXT DEFAULT 'USD',
    sizes TEXT[],
    
    merged_ids UUID[],
    primary_embedding VECTOR(512),
    
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    last_seen_at TIMESTAMP
);

CREATE INDEX idx_products_brand_category ON products(brand, category);
CREATE INDEX idx_products_embedding ON products USING ivfflat (primary_embedding vector_cosine_ops) WITH (lists = 100);

-- Table 4: Do-not-merge rules
CREATE TABLE identity_exclusions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_source_id_a UUID NOT NULL,
    product_source_id_b UUID NOT NULL,
    reason TEXT NOT NULL,
    created_by UUID,
    created_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(product_source_id_a, product_source_id_b)
);

-- Table 5: Audit trail for all facts
CREATE TABLE fact_provenance (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID,
    fact_type TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    confidence DECIMAL(3,2),
    model_version TEXT,
    computed_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP,
    metadata JSONB,
    
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_fact_provenance_product ON fact_provenance(product_id);
CREATE INDEX idx_fact_provenance_type ON fact_provenance(fact_type);

-- =============================================================================
-- MEASUREMENTS & CONFIDENCE TABLES
-- =============================================================================

-- Table 6: Brand size charts
CREATE TABLE measurements_truth (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    brand TEXT NOT NULL,
    category TEXT NOT NULL,
    gender TEXT NOT NULL,
    region TEXT DEFAULT 'US',
    
    size_data JSONB NOT NULL,
    
    source_url TEXT,
    verified_at TIMESTAMP,
    expires_at TIMESTAMP,
    confidence_score DECIMAL(3,2) DEFAULT 1.00,
    
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(brand, category, gender, region)
);

-- Table 7: Product-specific measurements
CREATE TABLE product_measurements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID REFERENCES products(id) ON DELETE CASCADE,
    size TEXT NOT NULL,
    
    measurements JSONB NOT NULL,
    
    source TEXT NOT NULL,
    confidence DECIMAL(3,2) NOT NULL,
    model_version TEXT,
    
    created_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(product_id, size)
);

CREATE INDEX idx_product_measurements_product ON product_measurements(product_id);

-- Table 8: Brand return policies
CREATE TABLE return_policies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    brand TEXT NOT NULL,
    region TEXT NOT NULL,
    
    return_window_days INTEGER,
    final_sale_threshold DECIMAL(10,2),
    restocking_fee DECIMAL(5,2),
    
    policy_url TEXT,
    summary TEXT,
    
    verified_at TIMESTAMP,
    expires_at TIMESTAMP,
    
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(brand, region)
);

-- Table 9: Aggregated confidence scores
CREATE TABLE confidence_facts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID REFERENCES products(id) ON DELETE CASCADE,
    
    measurement_reliability DECIMAL(3,2),
    measurement_source TEXT,
    
    return_summary JSONB,
    tactile_distribution JSONB,
    
    computed_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP DEFAULT NOW() + INTERVAL '7 days',
    depends_on UUID[],
    
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    
    UNIQUE(product_id)
);

CREATE INDEX idx_confidence_facts_product ON confidence_facts(product_id);

-- =============================================================================
-- USER DATA TABLES (RLS ENABLED)
-- =============================================================================

-- Table 10: User body measurements
CREATE TABLE user_measurements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    
    height DECIMAL(5,2),
    weight DECIMAL(5,2),
    chest DECIMAL(5,2),
    waist DECIMAL(5,2),
    hips DECIMAL(5,2),
    inseam DECIMAL(5,2),
    shoulder_width DECIMAL(5,2),
    
    source TEXT NOT NULL,
    confidence DECIMAL(3,2),
    photo_url TEXT,
    
    created_at TIMESTAMP DEFAULT NOW()
);

ALTER TABLE user_measurements ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view own measurements" 
    ON user_measurements FOR SELECT 
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own measurements" 
    ON user_measurements FOR INSERT 
    WITH CHECK (auth.uid() = user_id);

CREATE INDEX idx_user_measurements_user ON user_measurements(user_id);

-- Table 11: User wardrobe items
CREATE TABLE user_wardrobe (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    
    image_url TEXT NOT NULL,
    mask_url TEXT,
    
    category TEXT,
    color TEXT,
    fit_type TEXT,
    
    landmarks JSONB,
    anchor_measurement DECIMAL(5,2),
    
    embedding VECTOR(512),
    
    status TEXT DEFAULT 'pending',
    error_message TEXT,
    job_id UUID,
    
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

ALTER TABLE user_wardrobe ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can manage own wardrobe" 
    ON user_wardrobe FOR ALL 
    USING (auth.uid() = user_id);

CREATE INDEX idx_user_wardrobe_user ON user_wardrobe(user_id);
CREATE INDEX idx_user_wardrobe_embedding ON user_wardrobe USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- Table 12: User fit feedback
CREATE TABLE user_fit_feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    product_id UUID REFERENCES products(id),
    
    recommended_size TEXT NOT NULL,
    actual_fit TEXT NOT NULL,
    
    user_measurements_snapshot JSONB,
    product_measurements_snapshot JSONB,
    
    created_at TIMESTAMP DEFAULT NOW()
);

ALTER TABLE user_fit_feedback ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can manage own feedback" 
    ON user_fit_feedback FOR ALL 
    USING (auth.uid() = user_id);

CREATE INDEX idx_user_fit_feedback_user ON user_fit_feedback(user_id);

-- Table 13: VTON credits
CREATE TABLE user_credits (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    credits INTEGER DEFAULT 3,
    total_spent_credits INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

ALTER TABLE user_credits ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view own credits" 
    ON user_credits FOR SELECT 
    USING (auth.uid() = user_id);

-- =============================================================================
-- SYSTEM TABLES
-- =============================================================================

-- Table 14: Background job tracking
CREATE TABLE jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id),
    
    task_name TEXT NOT NULL,
    task_id TEXT NOT NULL UNIQUE,
    
    status TEXT DEFAULT 'queued',
    progress INTEGER DEFAULT 0,
    result JSONB,
    error JSONB,
    
    idempotency_key TEXT,
    
    created_at TIMESTAMP DEFAULT NOW(),
    started_at TIMESTAMP,
    completed_at TIMESTAMP
);

CREATE INDEX idx_jobs_user ON jobs(user_id);
CREATE INDEX idx_jobs_task_id ON jobs(task_id);

-- Table 15: Admin action logging
CREATE TABLE admin_audit_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_user_id UUID REFERENCES auth.users(id) NOT NULL,
    
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id UUID,
    
    before_state JSONB,
    after_state JSONB,
    metadata JSONB,
    
    ip_address INET,
    user_agent TEXT,
    
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_admin_audit_log_admin ON admin_audit_log(admin_user_id);
CREATE INDEX idx_admin_audit_log_created ON admin_audit_log(created_at DESC);

-- Table 16: GDPR compliance
CREATE TABLE data_deletion_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id) NOT NULL,
    
    request_type TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    
    created_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP
);

CREATE INDEX idx_deletion_requests_user ON data_deletion_requests(user_id);
CREATE INDEX idx_deletion_requests_status ON data_deletion_requests(status);

-- Table 17: User interaction events (for RL - Phase 2)
CREATE TABLE user_interaction_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id),
    session_id UUID NOT NULL,
    
    event_type TEXT NOT NULL,
    product_id UUID REFERENCES products(id),
    
    recommendation_position INTEGER,
    total_recommendations INTEGER,
    
    user_context_snapshot JSONB,
    product_features_snapshot JSONB,
    
    recommendation_model_version TEXT,
    
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_user_events_session ON user_interaction_events(session_id, created_at);
CREATE INDEX idx_user_events_user_type ON user_interaction_events(user_id, event_type);

-- =============================================================================
-- SEED DATA
-- =============================================================================

-- Insert scraper configs
INSERT INTO scrape_sources (domain, enabled, rate_limit) VALUES
    ('zara.com', true, 1.5),
    ('hm.com', true, 1.2),
    ('asos.com', true, 2.0),
    ('uniqlo.com', true, 1.0),
    ('nike.com', true, 0.8);

-- Insert return policies
INSERT INTO return_policies (brand, region, return_window_days, final_sale_threshold, restocking_fee) VALUES
    ('ASOS', 'US', 28, 0, 0),
    ('H&M', 'US', 30, 0, 0),
    ('Nike', 'US', 60, 0, 0),
    ('Zara', 'US', 30, 0, 0),
    ('Uniqlo', 'US', 30, 0, 0);

-- =============================================================================
-- STORAGE BUCKETS
-- =============================================================================

-- NOTE: Run these in Supabase Dashboard → Storage, not in SQL Editor

-- 1. Create wardrobe_private bucket
-- Dashboard → Storage → New Bucket
-- Name: wardrobe_private
-- Public: OFF

-- 2. Create body_private bucket
-- Dashboard → Storage → New Bucket
-- Name: body_private
-- Public: OFF

-- Then add RLS policies via SQL:

-- Wardrobe storage policies
INSERT INTO storage.buckets (id, name, public) 
VALUES ('wardrobe_private', 'wardrobe_private', false)
ON CONFLICT (id) DO NOTHING;

CREATE POLICY "Users can upload own wardrobe" 
    ON storage.objects FOR INSERT 
    WITH CHECK (
        bucket_id = 'wardrobe_private' AND
        auth.uid()::text = (storage.foldername(name))[1]
    );

CREATE POLICY "Users can view own wardrobe" 
    ON storage.objects FOR SELECT 
    USING (
        bucket_id = 'wardrobe_private' AND
        auth.uid()::text = (storage.foldername(name))[1]
    );

-- Body photo storage policies
INSERT INTO storage.buckets (id, name, public) 
VALUES ('body_private', 'body_private', false)
ON CONFLICT (id) DO NOTHING;

CREATE POLICY "Users can upload own body photos" 
    ON storage.objects FOR INSERT 
    WITH CHECK (
        bucket_id = 'body_private' AND
        auth.uid()::text = (storage.foldername(name))[1]
    );

CREATE POLICY "Users can view own body photos" 
    ON storage.objects FOR SELECT 
    USING (
        bucket_id = 'body_private' AND
        auth.uid()::text = (storage.foldername(name))[1]
    );

-- =============================================================================
-- COMPLETED!
-- =============================================================================

-- Verify tables
SELECT table_name 
FROM information_schema.tables 
WHERE table_schema = 'public' 
ORDER BY table_name;
