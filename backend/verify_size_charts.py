#!/usr/bin/env python3
"""
Verify size chart data in Supabase
"""

import os
import sys
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    
    return create_client(url, key)

def main():
    print("🔍 Verifying size chart data...\n")
    
    try:
        client = get_supabase_client()
        
        # Get all records
        result = client.table('measurements_truth').select('*').execute()
        records = result.data
        
        print(f"📊 Total records: {len(records)}\n")
        print("="*80)
        
        # Group by brand
        brands = {}
        for record in records:
            brand = record['brand']
            if brand not in brands:
                brands[brand] = []
            brands[brand].append(record)
        
        # Display by brand
        for brand, brand_records in sorted(brands.items()):
            print(f"\n📏 {brand.upper()}")
            print("-"*80)
            for record in brand_records:
                size_count = len(record['size_data'])
                print(f"  • {record['category']} ({record['gender']}): {size_count} sizes")
                print(f"    Sizes: {', '.join(record['size_data'].keys())}")
        
        print("\n" + "="*80)
        print(f"✅ Verification complete! {len(records)} records verified across {len(brands)} brands")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
