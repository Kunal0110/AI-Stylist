import logging
import os
import sys
from dotenv import load_dotenv
from supabase import create_client

# Setup logging
logging.basicConfig(level=logging.INFO)

# Load env
load_dotenv()
url = os.environ.get("SUPABASE_URL")
key = os.environ.get("SUPABASE_SERVICE_KEY")

if not url or not key:
    print("❌ Missing Supabase credentials")
    sys.exit(1)

supabase = create_client(url, key)

# Import worker logic
from worker.garment_analyzer import analyze_garment_background_task

def ensure_bucket(client):
    try:
        buckets = client.storage.list_buckets()
        existing = [b.name for b in buckets]
        if "wardrobe_private" not in existing:
            print("🪣 Creating 'wardrobe_private' bucket...")
            client.storage.create_bucket("wardrobe_private", options={"public": False})
        else:
            print("🪣 Bucket 'wardrobe_private' exists.")
    except Exception as e:
        print(f"⚠️ Bucket check failed: {e}")

import uuid

def test_worker():
    ensure_bucket(supabase)

    item_id = str(uuid.uuid4())
    print(f"🧪 Testing worker with ID: {item_id}")
    
    # Create a placeholdder record so update doesn't fail? 
    # Or just let it fail on update if record missing. 
    # But best to insert one.
    try:
        user_id = os.environ.get("TEST_USER_ID")
        if not user_id:
            print("❌ Set TEST_USER_ID in environment to run this script.")
            return
        
        # Insert test record
        supabase.table("user_wardrobe").insert({
            "id": item_id,
            "user_id": user_id,
            "image_url": "http://example.com/test.jpg",
            "category": "tops"
        }).execute()
        print("✅ Created test DB record")
    except Exception as e:
        print(f"⚠️  DB setup error (maybe exists): {e}")

    # Read image
    try:
        with open("test_shirt.jpg", "rb") as f:
            image_bytes = f.read()
    except:
        print("❌ test_shirt.jpg not found")
        return

    print("🏃 Running analysis...")
    # Assume 40.0 cm width anchor
    analyze_garment_background_task(supabase, item_id, image_bytes, anchor_measurement=40.0)
    print("✅ Analysis function returned.")

if __name__ == "__main__":
    test_worker()
