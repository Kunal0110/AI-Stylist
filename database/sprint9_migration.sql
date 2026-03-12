-- Sprint 9 Migration: Virtual Try-On Tables
-- Run in Supabase SQL Editor

-- =============================================================================
-- VTON RUNS TRACKING TABLE
-- =============================================================================

CREATE TABLE IF NOT EXISTS vton_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    wardrobe_item_id UUID REFERENCES user_wardrobe(id) ON DELETE SET NULL,

    -- Idempotency: prevents duplicate charges on retry
    idempotency_key TEXT NOT NULL UNIQUE,

    -- Provider: 'huggingface' | 'replicate'
    provider TEXT NOT NULL DEFAULT 'huggingface',
    provider_job_id TEXT,

    -- Status: queued | processing | completed | failed
    status TEXT NOT NULL DEFAULT 'queued',

    -- Input snapshot (no PII)
    person_image_url TEXT,       -- stored in tryon_private bucket
    garment_image_url TEXT,      -- from user_wardrobe.mask_url or image_url

    -- Output
    result_image_url TEXT,       -- stored in tryon_private bucket on completion
    result_metadata JSONB,       -- provider response metadata

    -- Cost tracking
    credits_used INTEGER NOT NULL DEFAULT 1,
    provider_cost_usd DECIMAL(8, 6) DEFAULT 0,  -- estimated provider cost

    -- Timestamps
    created_at TIMESTAMP DEFAULT NOW(),
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    failed_at TIMESTAMP,
    error_message TEXT
);

ALTER TABLE vton_runs ENABLE ROW LEVEL SECURITY;

-- Safe idempotent policy creation (no DROP — never destructive)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'vton_runs'
          AND policyname = 'Users can view own VTON runs'
    ) THEN
        CREATE POLICY "Users can view own VTON runs"
            ON vton_runs FOR SELECT
            USING (auth.uid() = user_id);
    END IF;
END;
$$;


CREATE INDEX IF NOT EXISTS idx_vton_runs_user ON vton_runs(user_id);
CREATE INDEX IF NOT EXISTS idx_vton_runs_status ON vton_runs(status);
CREATE INDEX IF NOT EXISTS idx_vton_runs_idempotency ON vton_runs(idempotency_key);
CREATE INDEX IF NOT EXISTS idx_vton_runs_created ON vton_runs(user_id, created_at DESC);

-- =============================================================================
-- USER CREDITS: Ensure new-user trigger grants 3 free credits
-- =============================================================================

-- Trigger: auto-grant 3 credits when a new user signs up
CREATE OR REPLACE FUNCTION grant_new_user_credits()
RETURNS TRIGGER LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
    -- Wrapped in inner block: credits failure must NEVER block auth signup
    BEGIN
        INSERT INTO user_credits (user_id, credits, total_spent_credits)
        VALUES (NEW.id, 3, 0)
        ON CONFLICT (user_id) DO NOTHING;
    EXCEPTION WHEN OTHERS THEN
        -- Log but swallow: user can still sign up even if credits grant fails
        RAISE WARNING 'grant_new_user_credits: failed for user %, error: %', NEW.id, SQLERRM;
    END;
    RETURN NEW;
END;
$$;

-- Safe idempotent trigger creation (no DROP needed)
-- Uses a DO block to skip if the trigger already exists
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_trigger
        WHERE tgname = 'on_new_user_credits'
    ) THEN
        CREATE TRIGGER on_new_user_credits
            AFTER INSERT ON auth.users
            FOR EACH ROW EXECUTE FUNCTION grant_new_user_credits();
    END IF;
END;
$$;

-- =============================================================================
-- DAILY VTON USAGE VIEW (for daily cap enforcement)
-- =============================================================================

CREATE OR REPLACE VIEW vton_daily_usage WITH (security_invoker = on) AS
SELECT
    user_id,
    COUNT(*) AS runs_today
FROM vton_runs
WHERE
    created_at >= CURRENT_DATE
    AND status NOT IN ('failed')
GROUP BY user_id;

-- =============================================================================
-- ATOMIC CREDIT FUNCTIONS
-- =============================================================================

CREATE OR REPLACE FUNCTION deduct_credits(p_user_id UUID, p_amount INT DEFAULT 1)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_new_balance INT;
BEGIN
    UPDATE user_credits
    SET
        credits = credits - p_amount,
        total_spent_credits = total_spent_credits + p_amount,
        updated_at = NOW()
    WHERE user_id = p_user_id
      AND credits >= p_amount
    RETURNING credits INTO v_new_balance;

    RETURN v_new_balance;
END;
$$;

CREATE OR REPLACE FUNCTION refund_credits(p_user_id UUID, p_amount INT DEFAULT 1)
RETURNS INT
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_new_balance INT;
BEGIN
    UPDATE user_credits
    SET
        credits = credits + p_amount,
        updated_at = NOW()
    WHERE user_id = p_user_id
    RETURNING credits INTO v_new_balance;

    RETURN v_new_balance;
END;
$$;

GRANT EXECUTE ON FUNCTION deduct_credits(UUID, INT) TO authenticated;
GRANT EXECUTE ON FUNCTION deduct_credits(UUID, INT) TO service_role;
GRANT EXECUTE ON FUNCTION refund_credits(UUID, INT) TO authenticated;
GRANT EXECUTE ON FUNCTION refund_credits(UUID, INT) TO service_role;
