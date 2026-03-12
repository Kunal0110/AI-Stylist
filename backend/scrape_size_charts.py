"""
Master script to scrape size charts for all brands
Run this to collect all size charts before Sprint 2
"""

import sys
import os

# Add worker/scrapers to path
sys.path.append(os.path.join(os.path.dirname(__file__), 'worker', 'scrapers'))

from size_chart_scraper import SizeChartScraper
from supabase import create_client
from dotenv import load_dotenv
from datetime import datetime
import json

load_dotenv()
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'), override=False)

# Initialize Supabase
supabase = create_client(
    os.getenv('SUPABASE_URL'),
    os.getenv('SUPABASE_SERVICE_KEY')
)

BRANDS = [
    'everlane',
    'allbirds',
    'outdoor_voices',
    'marine_layer',
    'girlfriend_collective',
    'richer_poorer',
    'taylor_stitch',
    'pistol_lake',
]


def insert_size_chart(chart_data):
    """Insert size chart into measurements_truth table"""
    
    try:
        result = supabase.table('measurements_truth').insert({
            'brand': chart_data['brand'],
            'category': chart_data['category'],
            'gender': chart_data['gender'],
            'region': chart_data['region'],
            'size_data': json.dumps(chart_data['size_data']),
            'source_url': chart_data['source_url'],
            'verified_at': datetime.now().isoformat(),
            'confidence_score': chart_data['confidence_score'],
        }).execute()
        
        print(f"  ✓ Inserted: {chart_data['brand']} - {chart_data['gender']}'s {chart_data['category']}")
        return result
    
    except Exception as e:
        if 'duplicate key' in str(e).lower():
            print(f"  ⚠ Skipped (already exists): {chart_data['brand']} - {chart_data['category']}")
        else:
            print(f"  ✗ Error inserting {chart_data['brand']}: {e}")
        return None


def scrape_all_brands():
    """Scrape size charts for all brands"""
    
    print("🎯 Starting size chart scraping for all brands...\n")
    
    total_charts = 0
    successful_inserts = 0
    
    with SizeChartScraper() as scraper:
        for brand in BRANDS:
            print(f"\n{'='*60}")
            print(f"📏 Scraping {brand.replace('_', ' ').title()}...")
            print(f"{'='*60}")
            
            try:
                charts = scraper.scrape_brand(brand)
                
                if not charts:
                    print(f"  ⚠ No charts found for {brand}")
                    continue
                
                print(f"  Found {len(charts)} size chart(s)")
                
                for chart in charts:
                    total_charts += 1
                    result = insert_size_chart(chart)
                    if result:
                        successful_inserts += 1
            
            except Exception as e:
                print(f"  ✗ Error scraping {brand}: {e}")
                continue
    
    print(f"\n{'='*60}")
    print(f"✅ SCRAPING COMPLETE!")
    print(f"{'='*60}")
    print(f"Total charts found: {total_charts}")
    print(f"Successfully inserted: {successful_inserts}")
    print(f"Skipped/Failed: {total_charts - successful_inserts}")
    
    # Verify in database
    result = supabase.table('measurements_truth').select('*', count='exact').execute()
    print(f"\nTotal charts in database: {result.count}")


if __name__ == "__main__":
    scrape_all_brands()
