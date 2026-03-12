-- Phase 22: outfit_recommendation_log
-- Persists high-confidence graded outfit pairs from the LangGraph pipeline.
-- Used by export_sft_dataset.py to build LoRA fine-tuning data.

CREATE TABLE IF NOT EXISTS outfit_recommendation_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_garment_id UUID REFERENCES user_wardrobe(id) ON DELETE SET NULL,
    candidate_product_id TEXT NOT NULL,  -- product_sources.id or products.id
    source_descriptor TEXT,
    candidate_descriptor TEXT,
    why_this_works TEXT,
    styling_tip TEXT,
    fabric_reason TEXT,
    fit_reason TEXT,
    color_reason TEXT,
    score_percentage NUMERIC(5,2),
    rerank_score NUMERIC(8,6),
    structured_strategy JSONB DEFAULT '{}'::JSONB,
    occasion TEXT,
    style_goal TEXT,
    llm_provider TEXT,
    strategy_mode TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Index for fast SFT export queries
CREATE INDEX IF NOT EXISTS idx_outfit_log_score 
    ON outfit_recommendation_log(score_percentage DESC);

CREATE INDEX IF NOT EXISTS idx_outfit_log_source 
    ON outfit_recommendation_log(source_garment_id);

CREATE INDEX IF NOT EXISTS idx_outfit_log_created 
    ON outfit_recommendation_log(created_at DESC);

-- RLS: service role can read/write all; users can only read their own source items
ALTER TABLE outfit_recommendation_log ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Service bypass for log"
    ON outfit_recommendation_log FOR ALL
    USING (current_setting('request.jwt.claims', true)::json->>'role' = 'service_role');
