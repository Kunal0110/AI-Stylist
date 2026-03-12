#!/bin/bash
set -e
source venv/bin/activate

# Steps 1-4 have already been completed


echo "Step 5: backfill_catalog_landmarks.py (Small batches to prevent OOM)"
# We offset by 300 since the scan internally grabs 300 at a time, keeping limit=10
for cat in pants jeans shorts; do
    echo "  -> Landmark category: $cat"
    for i in {0..8}; do
        python3 backfill_catalog_landmarks.py --limit 10 --category $cat --offset $((i*300))
    done
done

echo "Step 6: compute_confidence.py"
python3 compute_confidence.py

echo "Step 7: seed_affiliate_offers.py from-products"
python3 seed_affiliate_offers.py --from-products --limit 5000 --apply

echo "Step 8: seed_affiliate_offers.py manual csv/json"
if [ -f "data/imports/feed1.csv" ]; then
    python3 seed_affiliate_offers.py --csv data/imports/feed1.csv --network manual_seed --retailer "demo_retailer" --apply
fi
if [ -f "data/imports/feed2.json" ]; then
    python3 seed_affiliate_offers.py --json data/imports/feed2.json --network manual_seed --apply
fi

echo "Step 9: build_golden_qa_set.py"
python3 build_golden_qa_set.py --sample-size 300

echo "Step 10: Count products"
python3 -c "
import os
from supabase import create_client
from dotenv import load_dotenv

load_dotenv()
url = os.environ.get('SUPABASE_URL')
key = os.environ.get('SUPABASE_SERVICE_KEY')
client = create_client(url, key)
res = client.table('products').select('*', count='exact').limit(0).execute()
print(f'\n\n=== PIPELINE FINISHED ===\nTotal Products in DB: {res.count}')
"
