"""
Script to scrape reviews for specific products
Collects fit feedback from customer reviews
"""

import sys
import os
sys.path.append(os.path.join(os.path.dirname(__file__), 'worker', 'scrapers'))

from review_scraper import ReviewScraper
from supabase import create_client
from dotenv import load_dotenv
import json

load_dotenv()

# Initialize Supabase
supabase = create_client(
    os.getenv('SUPABASE_URL'),
    os.getenv('SUPABASE_SERVICE_KEY')
)


def get_products_to_scrape(limit=50):
    """Get product URLs that need reviews"""
    
    result = supabase.table('product_sources')\
        .select('id, canonical_url, source')\
        .limit(limit)\
        .execute()
    
    return result.data


def insert_review(product_source_id, review_data):
    """Insert review into product_reviews table"""
    
    try:
        fb = review_data['fit_feedback']
        # Keep payload aligned with product_reviews schema (Sprint 7 migration).
        result = supabase.table('product_reviews').insert({
            'product_source_id': product_source_id,
            'review_text': review_data['review_text'],
            'rating': review_data['rating'],
            'verified': review_data['verified'],
            'helpful_count': review_data['helpful_count'],
            
            # Fit feedback booleans
            'runs_small': fb.runs_small,
            'runs_large': fb.runs_large,
            'true_to_size': fb.true_to_size,
            'tight_chest': fb.tight_chest,
            'tight_shoulders': fb.tight_shoulders,
            'tight_waist': fb.tight_waist,
            'tight_hips': fb.tight_hips,
            'loose_chest': fb.loose_chest,
            'loose_waist': fb.loose_waist,
            'loose_hips': fb.loose_hips,
            'too_short': fb.too_short,
            'too_long': fb.too_long,
            'size_up': fb.size_up,
            'size_down': fb.size_down,
            'stretchy': fb.stretchy,
            'stiff': fb.stiff,
        }).execute()
        
        return result
    
    except Exception as e:
        print(f"    ✗ Error inserting review: {e}")
        return None


def scrape_product_reviews(product_id, product_url, max_reviews=20):
    """Scrape reviews for a single product"""
    
    print(f"  Scraping reviews from: {product_url[:60]}...")
    
    with ReviewScraper() as scraper:
        reviews = scraper.scrape_product_reviews(product_url, max_reviews=max_reviews)
        
        if not reviews:
            print(f"    ⚠ No reviews found")
            return 0
        
        print(f"    Found {len(reviews)} reviews")
        
        inserted = 0
        for review in reviews:
            result = insert_review(product_id, review)
            if result:
                inserted += 1
        
        print(f"    ✓ Inserted {inserted}/{len(reviews)} reviews")
        return inserted


def scrape_reviews_batch(limit=50, max_reviews_per_product=20):
    """Scrape reviews for multiple products"""
    
    print(f"🎯 Starting review scraping for {limit} products...\n")
    
    products = get_products_to_scrape(limit)
    
    total_reviews = 0
    successful_products = 0
    
    for i, product in enumerate(products, 1):
        print(f"\n[{i}/{len(products)}] {product['source']}:")
        
        try:
            count = scrape_product_reviews(
                product['id'],
                product['canonical_url'],
                max_reviews=max_reviews_per_product
            )
            
            if count > 0:
                successful_products += 1
                total_reviews += count
        
        except Exception as e:
            print(f"    ✗ Error: {e}")
            continue
    
    print(f"\n{'='*60}")
    print(f"✅ SCRAPING COMPLETE!")
    print(f"{'='*60}")
    print(f"Products processed: {len(products)}")
    print(f"Products with reviews: {successful_products}")
    print(f"Total reviews collected: {total_reviews}")
    
    # Verify in database
    result = supabase.table('product_reviews').select('*', count='exact').execute()
    print(f"Total reviews in database: {result.count}")


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='Scrape product reviews')
    parser.add_argument('--products', type=int, default=50, help='Number of products to scrape')
    parser.add_argument('--reviews', type=int, default=20, help='Max reviews per product')
    
    args = parser.parse_args()
    
    scrape_reviews_batch(limit=args.products, max_reviews_per_product=args.reviews)
