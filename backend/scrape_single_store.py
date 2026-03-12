#!/usr/bin/env python3
"""
Scrape ONE store at a time (avoids reactor issues)
Usage: python scrape_single_store.py outdoor_voices
"""

import sys
import os
import json
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

from scrapy.crawler import CrawlerProcess
from worker.scrapers.shopify_spider import ShopifySpider

STORES = {
    'everlane': 'everlane.com',
    'outdoor_voices': 'outdoorvoices.com',
    'allbirds': 'allbirds.com',
    'girlfriend': 'girlfriend.com',
    'richer_poorer': 'richer-poorer.com',
    'marine_layer': 'marinelayer.com',
    'taylor_stitch': 'taylorstitch.com',
    'pistol_lake': 'pistollake.com',
}


def _load_manifest_stores() -> dict[str, str]:
    manifest = Path(__file__).resolve().parent / "data" / "shopify_brand_candidates.json"
    if not manifest.exists():
        return {}
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        rows = payload.get("proposed_candidates") or []
        extra: dict[str, str] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            key = str(row.get("key") or "").strip()
            domain = str(row.get("domain") or "").strip()
            if key and domain:
                extra[key] = domain
        return extra
    except Exception as e:
        print(f"⚠ Failed to load shopify candidate manifest: {e}")
        return {}


STORES = {**_load_manifest_stores(), **STORES}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scrape_single_store.py <store_name>")
        print(f"Available stores: {', '.join(STORES.keys())}")
        sys.exit(1)
    
    store_name = sys.argv[1]
    
    if store_name not in STORES:
        print(f"❌ Unknown store: {store_name}")
        print(f"Available: {', '.join(STORES.keys())}")
        sys.exit(1)
    
    domain = STORES[store_name]
    
    print(f"\n🏪 Scraping {store_name} ({domain})...\n")
    
    settings = {
        'ROBOTSTXT_OBEY': True,
        'CONCURRENT_REQUESTS': 1,
        'DOWNLOAD_DELAY': 1.0,
        'USER_AGENT': 'Mozilla/5.0 (compatible; AIStylistBot/1.0)',
        'ITEM_PIPELINES': {
            'worker.scrapers.pipelines.SupabasePipeline': 300,
        },
        'LOG_LEVEL': 'INFO',
    }
    
    process = CrawlerProcess(settings)
    process.crawl(
        ShopifySpider,
        store_domain=domain,
        store_name=store_name
    )
    process.start()
    
    print(f"\n✅ {store_name} complete!")
