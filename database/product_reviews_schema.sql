-- Product Reviews Table with Fit Feedback
-- Add this to your existing schema

CREATE TABLE IF NOT EXISTS product_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_source_id UUID REFERENCES product_sources(id) ON DELETE CASCADE,
    
    -- Review content
    review_text TEXT NOT NULL,
    rating INTEGER CHECK (rating >= 1 AND rating <= 5),
    verified BOOLEAN DEFAULT false,
    helpful_count INTEGER DEFAULT 0,
    
    -- Fit feedback (extracted)
    runs_small BOOLEAN DEFAULT false,
    runs_large BOOLEAN DEFAULT false,
    true_to_size BOOLEAN DEFAULT false,
    
    -- Specific areas - tight
    tight_chest BOOLEAN DEFAULT false,
    tight_shoulders BOOLEAN DEFAULT false,
    tight_arms BOOLEAN DEFAULT false,
    tight_waist BOOLEAN DEFAULT false,
    tight_hips BOOLEAN DEFAULT false,
    tight_thighs BOOLEAN DEFAULT false,
    tight_calves BOOLEAN DEFAULT false,
    
    -- Specific areas - loose
    loose_chest BOOLEAN DEFAULT false,
    loose_shoulders BOOLEAN DEFAULT false,
    loose_arms BOOLEAN DEFAULT false,
    loose_waist BOOLEAN DEFAULT false,
    loose_hips BOOLEAN DEFAULT false,
   loose_length BOOLEAN DEFAULT false,
    
    -- Length issues
    too_short BOOLEAN DEFAULT false,
    too_long BOOLEAN DEFAULT false,
    perfect_length BOOLEAN DEFAULT false,
    
    -- Size recommendations
    size_up BOOLEAN DEFAULT false,
    size_down BOOLEAN DEFAULT false,
    
    -- Fit style
    fitted BOOLEAN DEFAULT false,
    relaxed BOOLEAN DEFAULT false,
    oversized BOOLEAN DEFAULT false,
    boxy BOOLEAN DEFAULT false,
    
    -- Material
    stretchy BOOLEAN DEFAULT false,
    shrinks BOOLEAN DEFAULT false,
    stiff BOOLEAN DEFAULT false,
    
    -- Customer profile (from Yotpo)
    customer_body_type TEXT,
    customer_height TEXT,
    customer_size_purchased TEXT,
    
    -- Structured fit notes
    fit_notes JSONB,
    extracted_phrases TEXT[],
    fit_confidence DECIMAL(3,2),
    absa_result JSONB,
    absa_model_version TEXT,
    analyzed_at TIMESTAMP,
    
    -- Metadata
    scraped_at TIMESTAMP NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL DEFAULT NOW() + INTERVAL '30 days',
    review_platform TEXT,  -- 'yotpo', 'judgeme', 'stamped', 'generic'

    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_product_reviews_product_source ON product_reviews(product_source_id);
CREATE INDEX IF NOT EXISTS idx_product_reviews_fit ON product_reviews(runs_small, runs_large, true_to_size) WHERE runs_small OR runs_large OR true_to_size;
CREATE INDEX IF NOT EXISTS idx_product_reviews_rating ON product_reviews(rating);
CREATE INDEX IF NOT EXISTS idx_product_reviews_verified ON product_reviews(verified) WHERE verified = true;
CREATE INDEX IF NOT EXISTS idx_product_reviews_expires ON product_reviews(expires_at);

-- Function to aggregate fit consensus for a product
CREATE OR REPLACE FUNCTION get_fit_consensus(source_id UUID)
RETURNS JSONB AS $$
DECLARE
    consensus JSONB;
    total_reviews INTEGER;
BEGIN
    SELECT COUNT(*) INTO total_reviews
    FROM product_reviews
    WHERE product_source_id = source_id;
    
    IF total_reviews = 0 THEN
        RETURN json_build_object('error', 'No reviews found');
    END IF;
    
    SELECT json_build_object(
        'total_reviews', total_reviews,
        'runs_small_pct', ROUND((COUNT(*) FILTER (WHERE runs_small)::DECIMAL / total_reviews * 100), 1),
        'runs_large_pct', ROUND((COUNT(*) FILTER (WHERE runs_large)::DECIMAL / total_reviews * 100), 1),
        'true_to_size_pct', ROUND((COUNT(*) FILTER (WHERE true_to_size)::DECIMAL / total_reviews * 100), 1),
        'tight_chest_pct', ROUND((COUNT(*) FILTER (WHERE tight_chest)::DECIMAL / total_reviews * 100), 1),
        'tight_waist_pct', ROUND((COUNT(*) FILTER (WHERE tight_waist)::DECIMAL / total_reviews * 100), 1),
        'size_up_pct', ROUND((COUNT(*) FILTER (WHERE size_up)::DECIMAL / total_reviews * 100), 1),
        'size_down_pct', ROUND((COUNT(*) FILTER (WHERE size_down)::DECIMAL / total_reviews * 100), 1),
        'stretchy_pct', ROUND((COUNT(*) FILTER (WHERE stretchy)::DECIMAL / total_reviews * 100), 1),
        'avg_rating', ROUND(AVG(rating)::DECIMAL, 2),
        'confidence', LEAST(total_reviews / 10.0, 1.0)
    ) INTO consensus
    FROM product_reviews
    WHERE product_source_id = source_id;
    
    RETURN consensus;
END;
$$ LANGUAGE plpgsql;

-- Update confidence_facts table to include review-based fit data
ALTER TABLE confidence_facts
ADD COLUMN IF NOT EXISTS fit_consensus JSONB,
ADD COLUMN IF NOT EXISTS review_count INTEGER DEFAULT 0,
ADD COLUMN IF NOT EXISTS review_confidence DECIMAL(3,2) DEFAULT 0.0;

ALTER TABLE product_reviews
ADD COLUMN IF NOT EXISTS absa_result JSONB,
ADD COLUMN IF NOT EXISTS absa_model_version TEXT,
ADD COLUMN IF NOT EXISTS analyzed_at TIMESTAMP;

COMMENT ON TABLE product_reviews IS 'Customer reviews with extracted fit feedback for fit intelligence';
COMMENT ON FUNCTION get_fit_consensus IS 'Aggregates fit feedback from reviews into consensus percentages';
