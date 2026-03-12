-- Sprint 10: Security Audit SQL Verification
-- Run in Supabase SQL Editor to verify RLS and privacy controls

-- =============================================================================
-- TC1: User A cannot read User B's wardrobe items
-- Verify RLS policy exists on user_wardrobe
-- =============================================================================
SELECT
    schemaname,
    tablename,
    policyname,
    permissive,
    cmd,
    qual
FROM pg_policies
WHERE tablename IN (
    'user_wardrobe', 'user_measurements', 'user_fit_feedback',
    'user_credits', 'vton_runs'
)
ORDER BY tablename, policyname;
-- Expected: each table has at least one policy with qual containing 'auth.uid()'

-- =============================================================================
-- TC2: PII check — no PII columns in product_reviews
-- =============================================================================
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'product_reviews'
  AND column_name IN ('email', 'name', 'username', 'author', 'phone', 'ip_address');
-- Expected: 0 rows

-- =============================================================================
-- TC3: Verify admin_audit_log has entries for admin actions
-- =============================================================================
SELECT COUNT(*) AS audit_entries FROM admin_audit_log;
-- Expected: > 0 (increases with each admin action)

-- =============================================================================
-- TC4: Check all user tables have RLS enabled
-- =============================================================================
SELECT
    relname AS table_name,
    relrowsecurity AS rls_enabled
FROM pg_class
WHERE relname IN (
    'user_wardrobe', 'user_measurements', 'user_fit_feedback',
    'user_credits', 'vton_runs', 'user_fit_feedback'
)
AND relkind = 'r';
-- Expected: rls_enabled = true for ALL rows

-- =============================================================================
-- TC5: GDPR — confirm user data is deletable via CASCADE
-- (dry run — do NOT actually execute the DELETE below in production)
-- =============================================================================
-- Check that all user tables have ON DELETE CASCADE or ON DELETE SET NULL
SELECT
    tc.table_name,
    kcu.column_name,
    rc.delete_rule
FROM information_schema.referential_constraints rc
JOIN information_schema.table_constraints tc
    ON tc.constraint_name = rc.constraint_name
JOIN information_schema.key_column_usage kcu
    ON kcu.constraint_name = rc.constraint_name
WHERE kcu.column_name = 'user_id'
  AND rc.delete_rule IN ('CASCADE', 'SET NULL')
ORDER BY tc.table_name;
-- Expected: all user tables listed with CASCADE or SET NULL
