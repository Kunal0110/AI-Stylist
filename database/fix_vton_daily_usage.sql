-- Run this in your Supabase SQL Editor to fix the warning
-- It makes the view use the invoker's permissions rather than the creator's

CREATE OR REPLACE VIEW public.vton_daily_usage WITH (security_invoker = on) AS
SELECT
    user_id,
    COUNT(*) AS runs_today
FROM public.vton_runs
WHERE
    created_at >= CURRENT_DATE
    AND status NOT IN ('failed')
GROUP BY user_id;
