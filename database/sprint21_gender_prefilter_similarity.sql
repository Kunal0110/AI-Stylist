-- Sprint 21: prefilter vector similarity results by effective product gender

CREATE OR REPLACE FUNCTION find_similar_products_gendered(
    query_embedding VECTOR(512),
    match_count INT DEFAULT 50,
    filter_category TEXT DEFAULT NULL,
    filter_color TEXT DEFAULT NULL,
    filter_max_price DECIMAL DEFAULT NULL,
    filter_genders TEXT[] DEFAULT NULL
)
RETURNS TABLE (
    source_id UUID,
    product_id UUID,
    name TEXT,
    brand TEXT,
    category TEXT,
    color TEXT,
    price DECIMAL,
    image_url TEXT,
    similarity FLOAT
)
LANGUAGE SQL STABLE
AS $$
    SELECT
        ps.id               AS source_id,
        ps.product_id       AS product_id,
        p.name              AS name,
        p.brand             AS brand,
        coalesce(p.category_override, p.category) AS category,
        ps.normalized_color AS color,
        ps.normalized_price AS price,
        (ps.image_urls)[1]  AS image_url,
        (1 - (ps.embedding <-> query_embedding))::FLOAT AS similarity
    FROM product_sources ps
    LEFT JOIN products p ON p.id = ps.product_id
    WHERE
        ps.embedding IS NOT NULL
        AND ps.product_id IS NOT NULL
        AND (
            filter_category IS NULL
            OR lower(coalesce(p.category_override, p.category, '')) = lower(filter_category)
        )
        AND (
            filter_genders IS NULL
            OR lower(coalesce(p.gender_override, p.gender, '')) = ANY (
                SELECT lower(x) FROM unnest(filter_genders) AS x
            )
        )
        AND (filter_color IS NULL OR ps.normalized_color ILIKE '%' || filter_color || '%')
        AND (filter_max_price IS NULL OR ps.normalized_price <= filter_max_price)
    ORDER BY ps.embedding <-> query_embedding ASC
    LIMIT match_count;
$$;

GRANT EXECUTE ON FUNCTION find_similar_products_gendered(VECTOR, INT, TEXT, TEXT, DECIMAL, TEXT[]) TO authenticated;
GRANT EXECUTE ON FUNCTION find_similar_products_gendered(VECTOR, INT, TEXT, TEXT, DECIMAL, TEXT[]) TO service_role;
