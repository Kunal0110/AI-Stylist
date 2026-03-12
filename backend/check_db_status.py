#!/usr/bin/env python3
"""
Quick script to check database state for Sprint 2
"""

import os
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

def main():
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    client = create_client(url, key)
    
    # Check product counts
    print("📊 Database Status Check\n")
    print("="*60)
    
    # Total products
    total = client.table('product_sources').select('id', count='exact').execute()
    print(f"Total products: {total.count}")
    
    # Products with image_urls
    with_images = client.table('product_sources')\
        .select('id', count='exact')\
        .not_.is_('image_urls', 'null')\
        .execute()
    print(f"Products with image_urls: {with_images.count}")
    
    # Products with normalized_title
    normalized = client.table('product_sources')\
        .select('id', count='exact')\
        .not_.is_('normalized_title', 'null')\
        .execute()
    print(f"Products normalized: {normalized.count}")
    
    # Products with embeddings
    with_embeddings = client.table('product_sources')\
        .select('id', count='exact')\
        .not_.is_('embedding', 'null')\
        .execute()
    print(f"Products with embeddings: {with_embeddings.count}")
    
    print("="*60)
    
    # Sample product
    sample = client.table('product_sources')\
        .select('id, source, canonical_url, normalized_title, image_urls')\
        .limit(1)\
        .execute()
    
    if sample.data:
        print("\n📦 Sample Product:")
        product = sample.data[0]
        print(f"  ID: {product['id']}")
        print(f"  Source: {product['source']}")
        print(f"  URL: {product['canonical_url']}")
        print(f"  Normalized Title: {product.get('normalized_title', 'NULL')}")
        print(f"  Image URLs: {product.get('image_urls', 'NULL')}")

if __name__ == "__main__":
    main()
