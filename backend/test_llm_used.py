import asyncio
from dotenv import load_dotenv
load_dotenv()
from supabase import create_client
import os

from worker.recommender import Recommender, SimilarityFilters

supabase_url = os.environ.get("SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_SERVICE_KEY")
supabase = create_client(supabase_url, supabase_key)

# Pick an item id from user_wardrobe
resp = supabase.table("user_wardrobe").select("*").limit(1).execute()
item_id = resp.data[0]["id"]
user_id = resp.data[0]["user_id"]

rec = Recommender(supabase, user_id=user_id)
filters = SimilarityFilters(
    compatibility_mode=True,
)
print("LLM Enabled:", rec._color_harmony_llm_enabled)
res = rec.find_similar(item_id, limit=5, filters=filters)

for r in res:
    print(r.product_id, "llm_used:", r.metadata.get("llm_used"))
