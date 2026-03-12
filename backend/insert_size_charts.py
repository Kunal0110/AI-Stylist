#!/usr/bin/env python3
"""
Direct size chart insertion script
Inserts manually collected size chart data into measurements_truth table
"""

import os
import sys
from dotenv import load_dotenv
from supabase import create_client, Client

# Load environment variables
load_dotenv()

def get_supabase_client() -> Client:
    """Initialize Supabase client"""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    
    return create_client(url, key)

# Size chart data collected from manual browser automation
SIZE_CHARTS = {
    "everlane": {
        "women_tops": {
            "XS": {"bust_cm": 81.3, "waist_cm": 63.5},
            "S": {"bust_cm": 86.4, "waist_cm": 68.6},
            "M": {"bust_cm": 91.4, "waist_cm": 73.7},
            "L": {"bust_cm": 99.1, "waist_cm": 81.3},
            "XL": {"bust_cm": 106.7, "waist_cm": 88.9},
        },
        "men_tops": {
            "XS": {"chest_cm": 86.4, "waist_cm": 73.7},
            "S": {"chest_cm": 91.4, "waist_cm": 78.7},
            "M": {"chest_cm": 96.5, "waist_cm": 83.8},
            "L": {"chest_cm": 104.1, "waist_cm": 91.4},
            "XL": {"chest_cm": 111.8, "waist_cm": 99.1},
            "XXL": {"chest_cm": 119.4, "waist_cm": 106.7},
        },
    },
    "allbirds": {
        "women_shoes": {
            "5": {"foot_length_cm": 22.0},
            "6": {"foot_length_cm": 23.0},
            "7": {"foot_length_cm": 24.0},
            "8": {"foot_length_cm": 25.0},
            "9": {"foot_length_cm": 26.0},
            "10": {"foot_length_cm": 27.0},
            "11": {"foot_length_cm": 28.0},
        },
        "men_shoes": {
            "8": {"foot_length_cm": 26.0},
            "9": {"foot_length_cm": 27.0},
            "10": {"foot_length_cm": 28.0},
            "11": {"foot_length_cm": 29.0},
            "12": {"foot_length_cm": 30.0},
            "13": {"foot_length_cm": 31.0},
            "14": {"foot_length_cm": 32.0},
        },
    },
    "marine_layer": {
        "women_tops": {
            "XS": {"bust_cm": 81.3, "waist_cm": 66.0, "hip_cm": 87.6},
            "S": {"bust_cm": 86.4, "waist_cm": 71.1, "hip_cm": 92.7},
            "M": {"bust_cm": 91.4, "waist_cm": 76.2, "hip_cm": 97.8},
            "L": {"bust_cm": 96.5, "waist_cm": 81.3, "hip_cm": 102.9},
            "XL": {"bust_cm": 104.1, "waist_cm": 88.9, "hip_cm": 110.5},
        },
        "women_bottoms": {
            "XS": {"waist_cm": 66.0, "hip_cm": 90.2},
            "S": {"waist_cm": 68.6, "hip_cm": 92.7},
            "M": {"waist_cm": 71.1, "hip_cm": 95.3},
            "L": {"waist_cm": 76.2, "hip_cm": 100.3},
            "XL": {"waist_cm": 83.8, "hip_cm": 108.0},
        },
        "men_tops": {
            "XS": {"chest_cm": 86.4, "waist_cm": 76.2, "hip_cm": 86.4},
            "S": {"chest_cm": 91.4, "waist_cm": 81.3, "hip_cm": 91.4},
            "M": {"chest_cm": 96.5, "waist_cm": 86.4, "hip_cm": 96.5},
            "L": {"chest_cm": 104.1, "waist_cm": 93.9, "hip_cm": 104.1},
            "XL": {"chest_cm": 111.8, "waist_cm": 101.6, "hip_cm": 111.8},
        },
        "men_bottoms": {
            "XS": {"waist_cm": 73.7, "hip_cm": 86.4},
            "S": {"waist_cm": 78.7, "hip_cm": 91.4},
            "M": {"waist_cm": 83.8, "hip_cm": 96.5},
            "L": {"waist_cm": 91.4, "hip_cm": 104.1},
            "XL": {"waist_cm": 99.1, "hip_cm": 111.8},
        },
    },
    "outdoor_voices": {
        "women_activewear": {
            "XS": {"chest_cm": 81.3, "waist_cm": 63.5, "hip_cm": 88.9},
            "S": {"chest_cm": 86.4, "waist_cm": 68.6, "hip_cm": 93.3},
            "M": {"chest_cm": 91.4, "waist_cm": 73.7, "hip_cm": 98.4},
            "L": {"chest_cm": 96.5, "waist_cm": 78.7, "hip_cm": 103.5},
            "XL": {"chest_cm": 101.6, "waist_cm": 83.8, "hip_cm": 108.6},
        },
        "men_activewear": {
            "XXS": {"chest_cm": 86.4, "waist_cm": 71.1, "hip_cm": 83.8},
            "XS": {"chest_cm": 91.4, "waist_cm": 76.2, "hip_cm": 88.9},
            "S": {"chest_cm": 96.5, "waist_cm": 81.3, "hip_cm": 93.9},
            "M": {"chest_cm": 101.6, "waist_cm": 86.4, "hip_cm": 99.1},
            "L": {"chest_cm": 107.3, "waist_cm": 91.4, "hip_cm": 104.8},
            "XL": {"chest_cm": 113.0, "waist_cm": 97.2, "hip_cm": 110.5},
            "XXL": {"chest_cm": 118.7, "waist_cm": 103.5, "hip_cm": 116.2},
            "XXXL": {"chest_cm": 124.5, "waist_cm": 109.2, "hip_cm": 121.9},
        },
    },
    "girlfriend_collective": {
        "tops": {
            "XXS": {"bust_cm": 76.2},
            "XS": {"bust_cm": 81.3},
            "S": {"bust_cm": 86.4},
            "M": {"bust_cm": 91.4},
            "L": {"bust_cm": 99.1},
            "XL": {"bust_cm": 106.7},
            "XXL": {"bust_cm": 113.7},
            "3XL": {"bust_cm": 121.9},
            "4XL": {"bust_cm": 130.2},
            "5XL": {"bust_cm": 138.4},
            "6XL": {"bust_cm": 146.7},
        },
        "bottoms": {
            "XXS": {"waist_cm": 58.4, "hip_cm": 83.8},
            "XS": {"waist_cm": 63.5, "hip_cm": 88.9},
            "S": {"waist_cm": 68.6, "hip_cm": 94.0},
            "M": {"waist_cm": 73.7, "hip_cm": 100.3},
            "L": {"waist_cm": 80.0, "hip_cm": 106.7},
            "XL": {"waist_cm": 86.4, "hip_cm": 113.0},
            "XXL": {"waist_cm": 93.3, "hip_cm": 121.9},
            "3XL": {"waist_cm": 100.3, "hip_cm": 130.2},
            "4XL": {"waist_cm": 107.3, "hip_cm": 138.4},
            "5XL": {"waist_cm": 114.3, "hip_cm": 146.7},
            "6XL": {"waist_cm": 121.9, "hip_cm": 154.9},
        },
    },
    "richer_poorer": {
        "women_tops": {
            "XS": {"bust_cm": 83.8, "waist_cm": 65.4},
            "S": {"bust_cm": 88.9, "waist_cm": 70.5},
            "M": {"bust_cm": 94.0, "waist_cm": 75.6},
            "L": {"bust_cm": 99.1, "waist_cm": 80.6},
            "XL": {"bust_cm": 104.1, "waist_cm": 85.7},
        },
        "men_tops": {
            "S": {"chest_cm": 94.0, "hip_cm": 94.0},
            "M": {"chest_cm": 101.6, "waist_cm": 81.3, "hip_cm": 101.6},
            "L": {"chest_cm": 109.2, "waist_cm": 88.9, "hip_cm": 109.2},
            "XL": {"chest_cm": 116.8, "waist_cm": 96.5, "hip_cm": 116.8},
            "XXL": {"chest_cm": 122.0, "waist_cm": 103.5},
        },
        "men_bottoms": {
            "30": {"waist_cm": 78.7, "hip_cm": 93.9},
            "32": {"waist_cm": 83.8, "hip_cm": 99.1},
            "34": {"waist_cm": 88.9, "hip_cm": 104.1},
            "36": {"waist_cm": 93.9, "hip_cm": 109.2},
        },
    },
    "taylor_stitch": {
        "men_tops": {
            "XS": {"chest_cm": 91.4},
            "S": {"chest_cm": 96.5},
            "M": {"chest_cm": 101.6},
            "L": {"chest_cm": 106.7},
            "XL": {"chest_cm": 111.8},
            "XXL": {"chest_cm": 116.8},
        },
        "men_bottoms": {
            "28": {"waist_cm": 76.2},
            "30": {"waist_cm": 81.3},
            "32": {"waist_cm": 86.4},
            "34": {"waist_cm": 91.4},
            "36": {"waist_cm": 96.5},
            "38": {"waist_cm": 101.6},
        },
    },
    "pistol_lake": {
        "men_tops": {
            "XS": {"chest_cm": 83.8, "waist_cm": 68.6},
            "S": {"chest_cm": 91.4, "waist_cm": 76.2},
            "M": {"chest_cm": 99.1, "waist_cm": 83.8},
            "L": {"chest_cm": 106.7, "waist_cm": 91.4},
            "XL": {"chest_cm": 114.3, "waist_cm": 99.1},
            "XXL": {"chest_cm": 121.9, "waist_cm": 106.7},
        },
        "men_bottoms": {
            "S": {"waist_cm": 74.9, "inseam_cm": 83.8},
            "M": {"waist_cm": 81.3, "inseam_cm": 83.8},
            "L": {"waist_cm": 86.4, "inseam_cm": 83.8},
            "XL": {"waist_cm": 93.3, "inseam_cm": 83.8},
        },
    },
}

def insert_size_charts(client: Client):
    """Insert all size chart data into measurements_truth table"""
    
    total_inserted = 0
    total_skipped = 0
    total_errors = 0
    
    for brand, categories in SIZE_CHARTS.items():
        print(f"\n{'='*60}")
        print(f"📏 Inserting {brand.title()} size charts...")
        print('='*60)
        
        for category, sizes in categories.items():
            # Standardize gender to 'female' or 'male' (not 'women'/'men' to match user profiles)
            if 'women' in category.lower() or 'female' in category.lower():
                gender = 'female'
            elif 'men' in category.lower() or 'male' in category.lower():
                gender = 'male'
            else:
                gender = 'unisex'
                
            # Standardize category to 'tops', 'bottoms', 'shoes', 'activewear'
            std_cat = category.lower().replace('women_', '').replace('men_', '').replace('unisex_', '')
            
            # Map brand names properly
            db_brand = brand
            if brand == "girlfriend_collective":
                db_brand = "girlfriend"
            
            # Special logic for outdoor_voices activewear: duplicate into tops and bottoms
            # so the DB matcher can find it for either.
            cat_list = [std_cat]
            if brand == "outdoor_voices" and std_cat == "activewear":
                cat_list = ["tops", "bottoms"]
            
            for c in cat_list:
                try:
                    # Prepare the record with all sizes
                    record = {
                        'brand': db_brand,
                        'category': c,
                        'gender': gender,
                        'region': 'US',
                        'size_data': sizes,  # All sizes for this category
                        'source_url': f'https://www.{db_brand}.com',
                    }
                    
                    # Insert into database
                    result = client.table('measurements_truth').insert(record).execute()
                    
                    print(f"  ✓ {db_brand}/{c}/{gender}: {len(sizes)} sizes")
                    total_inserted += 1
                
                except Exception as e:
                    error_msg = str(e)
                    if 'duplicate' in error_msg.lower() or 'unique' in error_msg.lower():
                        print(f"  ⊙ Skipped {brand}/{category}/{gender} (already exists)")
                        total_skipped += 1
                    else:
                        print(f"  ✗ Error inserting {brand}/{category}/{gender}: {e}")
                        total_errors += 1
    
    print(f"\n{'='*60}")
    print("📊 SUMMARY")
    print('='*60)
    print(f"✓ Successfully inserted: {total_inserted} records")
    print(f"⊙ Skipped (duplicates): {total_skipped} records")
    print(f"✗ Errors: {total_errors} records")
    print(f"📈 Total processed: {total_inserted + total_skipped + total_errors} records")
    print('='*60)

def main():
    print("🎯 Starting size chart data insertion...\n")
    
    try:
        client = get_supabase_client()
        insert_size_charts(client)
        print("\n✅ Data insertion complete!")
        
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
