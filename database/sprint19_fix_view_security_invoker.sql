-- Sprint 19: Force security_invoker on analytics/usage views flagged by Supabase linter
-- Safe to run multiple times.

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

CREATE OR REPLACE VIEW public.vton_daily_usage WITH (security_invoker = on) AS
SELECT
    user_id,
    COUNT(*) AS runs_today
FROM public.vton_runs
WHERE
    created_at >= CURRENT_DATE
    AND status NOT IN ('failed')
GROUP BY user_id;

