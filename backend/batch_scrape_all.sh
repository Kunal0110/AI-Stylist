#!/bin/bash
# Batch scrape all remaining stores

echo "🏪 Batch Scraping Remaining Stores..."
echo ""

stores=("allbirds" "girlfriend" "richer_poorer" "marine_layer" "taylor_stitch" "pistol_lake")

for store in "${stores[@]}"; do
    echo "================================"
    echo "Scraping: $store"
    echo "================================"
    
    python scrape_single_store.py "$store"
    
    echo ""
    echo "✅ $store complete. Waiting 5 seconds before next store..."
    sleep 5
done

echo ""
echo "╔════════════════════════════════════════╗"
echo "║  ALL STORES SCRAPED!                   ║"
echo "╚════════════════════════════════════════╝"
