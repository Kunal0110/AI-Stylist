import os
from supabase import create_client
from dotenv import load_dotenv

load_dotenv()
url = os.environ.get('SUPABASE_URL')
key = os.environ.get('SUPABASE_SERVICE_KEY')
client = create_client(url, key)

tables = [
    'products',
    'product_classification_facts',
    'product_style_attributes',
    'product_landmarks',
    'confidence_facts',
    'affiliate_feed_offers',
]

print("=== CURRENT DATABASE STATS ===")
for t in tables:
    try:
        count = client.table(t).select('*', count='exact').limit(0).execute().count
        print(f"{t}: {count}")
    except Exception as e:
        print(f"{t}: Error - {e}")

print("\n(Note: The pipeline has 2495 total products to process.)")
