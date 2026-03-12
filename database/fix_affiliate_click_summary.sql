-- Run this in your Supabase SQL Editor to fix the warning
-- It makes the view use the invoker's permissions rather than the creator's

CREATE OR REPLACE VIEW public.affiliate_click_summary WITH (security_invoker = on) AS
SELECT
    brand,
    COUNT(*) AS total_clicks,
    COUNT(*) FILTER (WHERE converted) AS conversions,
    SUM(commission_usd) AS total_commission_usd,
    DATE_TRUNC('day', clicked_at) AS click_date
FROM public.affiliate_clicks
GROUP BY brand, click_date
ORDER BY click_date DESC, total_clicks DESC;
