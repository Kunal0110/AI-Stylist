-- Sprint: Affiliate Click Tracking Table
-- Logs every "Buy" click for commission attribution and analytics.
-- Run in Supabase SQL Editor.

CREATE TABLE IF NOT EXISTS affiliate_clicks (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id    UUID REFERENCES products(id) ON DELETE SET NULL,
    user_id       UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    brand         TEXT,
    source_url    TEXT NOT NULL,
    buy_url       TEXT NOT NULL,       -- includes ?ref=aistylist tracking param
    clicked_at    TIMESTAMP NOT NULL DEFAULT NOW(),
    converted     BOOLEAN DEFAULT false,   -- set to true when brand confirms purchase
    commission_usd DECIMAL(8,2)            -- filled when commission is confirmed
);

-- Index for analytics queries
CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_product ON affiliate_clicks(product_id);
CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_user    ON affiliate_clicks(user_id);
CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_brand   ON affiliate_clicks(brand, clicked_at DESC);
CREATE INDEX IF NOT EXISTS idx_affiliate_clicks_date    ON affiliate_clicks(clicked_at DESC);

-- Enable RLS: users can only see their own click history
ALTER TABLE affiliate_clicks ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE tablename = 'affiliate_clicks'
          AND policyname = 'Users can view own clicks'
    ) THEN
        CREATE POLICY "Users can view own clicks"
            ON affiliate_clicks FOR SELECT
            USING (auth.uid() = user_id OR user_id IS NULL);
    END IF;
END;
$$;

-- Analytics view: clicks per brand (admin use only)
CREATE OR REPLACE VIEW affiliate_click_summary WITH (security_invoker = on) AS
SELECT
    brand,
    COUNT(*) AS total_clicks,
    COUNT(*) FILTER (WHERE converted) AS conversions,
    SUM(commission_usd) AS total_commission_usd,
    DATE_TRUNC('day', clicked_at) AS click_date
FROM affiliate_clicks
GROUP BY brand, click_date
ORDER BY click_date DESC, total_clicks DESC;
