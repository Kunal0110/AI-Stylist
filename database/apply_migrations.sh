#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${SUPABASE_DB_URL:-}" ]]; then
  echo "SUPABASE_DB_URL is required"
  exit 1
fi

FILES=(
  "database/schema.sql"
  "database/add_source_url.sql"
  "database/affiliate_clicks.sql"
  "database/enable_realtime.sql"
  "database/product_reviews_schema.sql"
  "database/sprint7_migration.sql"
  "database/sprint8_migration.sql"
  "database/sprint9_migration.sql"
  "database/sprint10_security_audit.sql"
  "database/sprint11_live_rag_brand_intelligence.sql"
  "database/sprint12_category_intent_cache.sql"
  "database/sprint13_foundation_completion.sql"
  "database/sprint14_hrnet_fit_and_style.sql"
  "database/sprint15_experience_affiliate_ux.sql"
  "database/sprint16_recommendation_intent_capture.sql"
  "database/sprint17_data_quality_and_observability.sql"
  "database/sprint18_saved_products_lists.sql"
  "database/sprint19_fix_view_security_invoker.sql"
  "database/sprint20_exact_category_similarity.sql"
  "database/sprint21_gender_prefilter_similarity.sql"
)

for file in "${FILES[@]}"; do
  if [[ -f "$file" ]]; then
    echo "Applying $file"
    psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -f "$file"
  fi
done

echo "All migrations applied."
