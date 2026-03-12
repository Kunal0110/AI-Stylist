-- Phase 21: RLHF Telemetry Tracking table

CREATE TYPE interaction_type AS ENUM ('VIEWED', 'DISMISSED', 'SAVED', 'PURCHASED');

CREATE TABLE IF NOT EXISTS user_outfit_interactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE,
    session_id UUID NULL,
    source_garment_id UUID REFERENCES user_wardrobe(id) ON DELETE SET NULL,
    recommended_candidate_id UUID REFERENCES product_sources(id) ON DELETE SET NULL,
    action_type interaction_type NOT NULL,
    context_data JSONB DEFAULT '{}'::JSONB, -- Holds the strategy, occasion, or visual descriptors evaluated
    reward_score NUMERIC(5,2) GENERATED ALWAYS AS (
        CASE 
            WHEN action_type = 'VIEWED' THEN 0.5
            WHEN action_type = 'DISMISSED' THEN -1.0
            WHEN action_type = 'SAVED' THEN 2.0
            WHEN action_type = 'PURCHASED' THEN 5.0
            ELSE 0.0
        END
    ) STORED,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for fast reward data extraction for DPO JSONL scripts later
CREATE INDEX idx_user_outfit_interactions_source_id ON user_outfit_interactions(source_garment_id);
CREATE INDEX idx_user_outfit_interactions_reward ON user_outfit_interactions(reward_score);

-- RLS policies
ALTER TABLE user_outfit_interactions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can insert their own interactions."
    ON user_outfit_interactions
    FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can view their own interactions."
    ON user_outfit_interactions
    FOR SELECT
    USING (auth.uid() = user_id);

-- System service can read all for telemetry
CREATE POLICY "Service bypass for interactions"
    ON user_outfit_interactions
    FOR ALL
    USING (current_setting('request.jwt.claims', true)::json->>'role' = 'service_role');
