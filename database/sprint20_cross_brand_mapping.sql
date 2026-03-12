-- Migration: sprint20_cross_brand_mapping.sql
-- Description: Creates a table to hold pre-computed, dynamic sizing equivalencies across brands.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS public.cross_brand_size_mapping (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    category text NOT NULL, -- e.g. "tops", "bottoms"
    gender text NOT NULL, -- e.g. "male", "female"
    
    source_brand text NOT NULL,
    source_size text NOT NULL,
    
    target_brand text NOT NULL,
    target_size text NOT NULL,
    
    match_score float NOT NULL, -- 0.0 to 1.0 (1.0 = mathematically identical physical dimensions)
    dimension_diffs jsonb NOT NULL DEFAULT '{}'::jsonb, -- e.g. {"bust_cm_diff": 2.5, "waist_cm_diff": -1.0}
    
    created_at timestamptz DEFAULT now(),
    updated_at timestamptz DEFAULT now(),
    
    -- Ensure we only compute one row per source -> target mapping
    CONSTRAINT unique_brand_size_mapping UNIQUE (source_brand, source_size, target_brand, category, gender)
);

-- Indexes for lightning fast lookups from the UI/recommender engine
CREATE INDEX idx_cross_brand_mapping_source ON public.cross_brand_size_mapping(source_brand, source_size, category, gender);
CREATE INDEX idx_cross_brand_mapping_target ON public.cross_brand_size_mapping(target_brand, target_size, category, gender);

-- Add updated_at trigger
CREATE OR REPLACE FUNCTION update_cross_brand_mapping_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_cross_brand_mapping_updated_at ON public.cross_brand_size_mapping;
CREATE TRIGGER trigger_cross_brand_mapping_updated_at
    BEFORE UPDATE ON public.cross_brand_size_mapping
    FOR EACH ROW
    EXECUTE FUNCTION update_cross_brand_mapping_updated_at();

-- RLS Policies
ALTER TABLE public.cross_brand_size_mapping ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Enable read access for all users"
    ON public.cross_brand_size_mapping
    FOR SELECT
    USING (true);

-- Application metadata
COMMENT ON TABLE public.cross_brand_size_mapping IS 'Pre-computed Euclidean distance matches mapping a physical clothing size in one brand to its closest equivalent in another brand.';
