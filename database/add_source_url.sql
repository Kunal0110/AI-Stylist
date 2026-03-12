-- Add source_url column to products table for affiliate linking
-- This stores the direct product page URL from the brand's website.
-- Run in Supabase SQL Editor.

ALTER TABLE products ADD COLUMN IF NOT EXISTS source_url TEXT;

-- Backfill source_url from product_sources.canonical_url
-- (confirmed column name via information_schema check)
UPDATE products p
SET source_url = ps.canonical_url
FROM product_sources ps
WHERE ps.id = ANY(p.merged_ids::UUID[])
  AND ps.canonical_url IS NOT NULL
  AND p.source_url IS NULL;

-- Index for affiliate tracking lookups
CREATE INDEX IF NOT EXISTS idx_products_source_url ON products(id) WHERE source_url IS NOT NULL;
