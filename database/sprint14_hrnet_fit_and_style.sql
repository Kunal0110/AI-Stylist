-- Sprint 14: HRNet fit intelligence + style attribute layer
-- Safe to run multiple times.

CREATE TABLE IF NOT EXISTS product_landmarks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    category TEXT,
    model_name TEXT NOT NULL DEFAULT 'hrnet_w48_deepfashion2',
    model_version TEXT,
    image_url TEXT,
    landmarks JSONB NOT NULL,
    avg_confidence DECIMAL(5,4) DEFAULT 0,
    reliability_score DECIMAL(5,4) DEFAULT 0,
    source TEXT DEFAULT 'catalog_image',
    computed_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(product_id, model_name)
);

CREATE INDEX IF NOT EXISTS idx_product_landmarks_product ON product_landmarks(product_id);
CREATE INDEX IF NOT EXISTS idx_product_landmarks_category ON product_landmarks(category);
CREATE INDEX IF NOT EXISTS idx_product_landmarks_reliability ON product_landmarks(reliability_score DESC);

CREATE TABLE IF NOT EXISTS product_style_attributes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    style_tags TEXT[] DEFAULT '{}',
    fabric_tags TEXT[] DEFAULT '{}',
    occasion_tags TEXT[] DEFAULT '{}',
    color_theory_tags TEXT[] DEFAULT '{}',
    confidence DECIMAL(5,4) DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'llm_text_extraction',
    model_name TEXT,
    model_version TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    computed_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(product_id)
);

CREATE INDEX IF NOT EXISTS idx_product_style_attributes_product ON product_style_attributes(product_id);
CREATE INDEX IF NOT EXISTS idx_product_style_attributes_style_tags ON product_style_attributes USING GIN(style_tags);
CREATE INDEX IF NOT EXISTS idx_product_style_attributes_occasion_tags ON product_style_attributes USING GIN(occasion_tags);

