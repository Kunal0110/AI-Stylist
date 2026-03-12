#!/usr/bin/env python3
"""
Cross-Brand Size Mapping Engine
Automatically calculates distance logic across all physical sizing metrics stored in `measurements_truth`
to build a mapping of equivalent sizes between brands.
"""

import os
import sys
import math
import json
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv(os.path.join(os.getcwd(), '.env'))

def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)

def calculate_distance(size_a, size_b, keys):
    """
    Computes a weighted Euclidean distance based on common measurement keys.
    Returns (distance, matched_keys, diffs_json).
    """
    diffs = {}
    sum_sq = 0.0
    matched_keys = 0
    
    # Core dimensions have slightly higher weight
    weights = {
        'bust_cm': 1.5,
        'chest_cm': 1.5,
        'waist_cm': 1.2,
        'hip_cm': 1.0,
        'foot_length_cm': 2.0,
    }
    
    for k in keys:
        if k in size_a and k in size_b:
            val_a = float(size_a[k])
            val_b = float(size_b[k])
            diff = val_b - val_a
            diffs[f"{k}_diff"] = round(diff, 2)
            
            w = weights.get(k, 1.0)
            sum_sq += ((diff * w) ** 2)
            matched_keys += 1
            
    if matched_keys == 0:
        return float('inf'), 0, {}
        
    distance = math.sqrt(sum_sq)
    return distance, matched_keys, diffs

def compute_mappings():
    client = get_supabase_client()
    
    print("Fetching measurements_truth data...")
    res = client.table("measurements_truth").select("*").execute()
    records = res.data
    
    # Organize by Category -> Gender -> Brand -> Size Name -> Measurements
    # e.g. tree["tops"]["female"]["everlane"]["M"] = {"bust_cm": 91.4...}
    tree = {}
    for r in records:
        cat = r['category']
        gen = r['gender']
        brand = r['brand']
        size_data = r.get('size_data', {})
        
        if cat not in tree:
            tree[cat] = {}
        if gen not in tree[cat]:
            tree[cat][gen] = {}
        
        if brand not in tree[cat][gen]:
            tree[cat][gen][brand] = {}
        
        # Merge if multiple records exist (e.g. from different region updates)
        tree[cat][gen][brand].update(size_data)

    print(f"Loaded {len(records)} measurements records.")
    
    upsert_payloads = []
    
    for cat, genders in tree.items():
        for gen, brands in genders.items():
            brand_names = list(brands.keys())
            
            # Compare every Brand A against every Brand B
            for i, source_brand in enumerate(brand_names):
                source_sizes = brands[source_brand]
                
                for target_brand in brand_names:
                    if source_brand == target_brand:
                        continue
                        
                    target_sizes = brands[target_brand]
                    
                    # For every Size in Brand A... find closest Match in Brand B
                    for src_size, src_dims in source_sizes.items():
                        
                        best_distance = float('inf')
                        best_target_size = None
                        best_diffs = {}
                        
                        # Gather common measurement keys
                        src_keys = set(src_dims.keys())
                        
                        for tgt_size, tgt_dims in target_sizes.items():
                            tgt_keys = set(tgt_dims.keys())
                            common_keys = src_keys.intersection(tgt_keys)
                            
                            if not common_keys:
                                continue
                                
                            dist, matched_count, diffs = calculate_distance(src_dims, tgt_dims, common_keys)
                            
                            if dist < best_distance:
                                best_distance = dist
                                best_target_size = tgt_size
                                best_diffs = diffs
                        
                        if best_target_size:
                            # Normalize distance to a 0.0 - 1.0 "match score" heuristic.
                            # A distance of 0 means 1.0 (perfect). A distance of say, 12cm off is roughly 0.0.
                            score = max(0.0, 1.0 - (best_distance / 12.0))
                            
                            upsert_payloads.append({
                                "category": cat,
                                "gender": gen,
                                "source_brand": source_brand,
                                "source_size": src_size,
                                "target_brand": target_brand,
                                "target_size": best_target_size,
                                "match_score": round(score, 4),
                                "dimension_diffs": best_diffs
                            })

    print(f"\nCalculated {len(upsert_payloads)} total cross-brand size mappings.")
    
    if upsert_payloads:
        print("Upserting into database...")
        # Since on_conflict doesn't work perfectly on Supabase without explicit constraints,
        # we will wipe and rebuild to keep logic simple since this is an async batch process.
        
        # Delete old mappings
        client.table("cross_brand_size_mapping").delete().neq('id', '00000000-0000-0000-0000-000000000000').execute()
        
        # Insert chunked payloads
        chunk_size = 500
        for i in range(0, len(upsert_payloads), chunk_size):
            chunk = upsert_payloads[i:i + chunk_size]
            client.table("cross_brand_size_mapping").insert(chunk).execute()
        
        print("✅ Finished mapping generation gracefully.")
    else:
        print("No valid mappings could be computed.")

if __name__ == "__main__":
    compute_mappings()
