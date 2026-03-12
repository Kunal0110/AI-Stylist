import os
import time
from supabase import create_client
from dotenv import load_dotenv
from worker.gender_inference import infer_gender

def main():
    load_dotenv()
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        print("Missing Supabase credentials")
        return

    client = create_client(url, key)

    print("Fetching unisex products to evaluate...")
    
    # We load in batches in case there are too many (e.g. limit 1000)
    res = client.table("products").select("id, brand, name, category, source_url, gender").eq("gender", "unisex").execute()
    products = res.data or []
    
    print(f"Found {len(products)} products currently labeled as 'unisex'.")

    updates = []
    
    for p in products:
        inferred = infer_gender(
            raw_data={"category": p.get("category") or ""},
            normalized_title=p.get("name") or "",
            canonical_url=p.get("source_url") or "",
            source=p.get("brand") or ""
        ).strip().lower()
        
        target_gender = "female" if inferred in {"women", "female"} else ("male" if inferred in {"men", "male"} else "unisex")
        
        if target_gender != "unisex":
            updates.append({
                "id": p["id"],
                "gender": target_gender
            })

    print(f"Algorithm identified {len(updates)} products that should be reassigned.")
    
    # Process updates individually to avoid not-null constraint on upset
    success_count = 0
    for update in updates:
        try:
            client.table("products").update({"gender": update["gender"]}).eq("id", update["id"]).execute()
            success_count += 1
        except Exception as e:
            print(f"Error updating product {update['id']}: {e}")
            
    print(f"Successfully updated {success_count} products.")
    
    # Also recalculate all products that are 'male' or 'female' just in case Girlfriend is marked male.
    res2 = client.table("products").select("id, brand, name, category, source_url, gender").neq("gender", "unisex").execute()
    other_products = res2.data or []
    
    other_updates = []
    for p in other_products:
        inferred = infer_gender(
            raw_data={"category": p.get("category") or ""},
            normalized_title=p.get("name") or "",
            canonical_url=p.get("source_url") or "",
            source=p.get("brand") or ""
        ).strip().lower()
        
        target_gender = "female" if inferred in {"women", "female"} else ("male" if inferred in {"men", "male"} else "unisex")
        
        if target_gender != p["gender"] and target_gender != "unisex":
            other_updates.append({
                "id": p["id"],
                "gender": target_gender
            })
            
    print(f"Algorithm identified {len(other_updates)} already-gendered products that need correction.")
    
    success_count_other = 0
    for update in other_updates:
        try:
            client.table("products").update({"gender": update["gender"]}).eq("id", update["id"]).execute()
            success_count_other += 1
        except Exception as e:
            print(f"Error correcting product {update['id']}: {e}")
            
    print(f"Successfully corrected {success_count_other} other products.")

if __name__ == "__main__":
    main()
