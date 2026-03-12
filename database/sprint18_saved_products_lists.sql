-- Sprint 18: User saved products / compare list persistence
-- Safe to run multiple times.

CREATE TABLE IF NOT EXISTS user_product_lists (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    list_type TEXT NOT NULL DEFAULT 'bookmark',
    position INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, product_id, list_type)
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'user_product_lists_type_allowed'
    ) THEN
        ALTER TABLE user_product_lists
        ADD CONSTRAINT user_product_lists_type_allowed
        CHECK (list_type IN ('bookmark','compare')) NOT VALID;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_user_product_lists_user_type_pos
    ON user_product_lists(user_id, list_type, position NULLS LAST, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_user_product_lists_product
    ON user_product_lists(product_id);

ALTER TABLE user_product_lists ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'user_product_lists'
          AND policyname = 'user_product_lists_own_all'
    ) THEN
        CREATE POLICY user_product_lists_own_all
        ON user_product_lists FOR ALL
        USING (auth.uid() = user_id)
        WITH CHECK (auth.uid() = user_id);
    END IF;
END $$;

