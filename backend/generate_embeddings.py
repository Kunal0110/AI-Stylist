#!/usr/bin/env python3
"""
Embedding Generation Script

Generates FashionCLIP embeddings for product images and stores them in product_sources table.

Usage:
    ./venv/bin/python3 generate_embeddings.py --batch-size 16 --skip-existing --device mps
"""

import os
import sys
import time
import argparse
import numpy as np
from typing import List, Dict
from dotenv import load_dotenv
from supabase import create_client, Client
from worker.embedding_generator import FashionCLIPEmbedder
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv()

EMBEDDING_MODEL_VERSION = os.getenv("EMBEDDING_MODEL_VERSION", "patrickjohncyh/fashion-clip")
EMBEDDING_PIPELINE_VERSION = os.getenv("EMBEDDING_PIPELINE_VERSION", "sprint13")


def get_supabase_client() -> Client:
    """Create Supabase client"""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    
    return create_client(url, key)


def extract_image_urls(raw_data: Dict) -> List[str]:
    """
    Extract image URLs from raw_data JSONB.
    
    Images are stored in raw_data['image'] as a list of URLs.
    Falls back to checking 'images', 'image_url', etc.
    """
    if not raw_data or not isinstance(raw_data, dict):
        return []
    
    for key in ['image', 'images', 'image_url', 'image_urls', 'media']:
        val = raw_data.get(key)
        if val:
            if isinstance(val, list):
                return [str(u) for u in val if u]
            elif isinstance(val, str):
                return [val]
    
    return []


def get_remaining_count(client: Client) -> int:
    """Get count of products still needing embeddings."""
    try:
        result = client.table('product_sources')\
            .select('id', count='exact')\
            .is_('embedding', 'null')\
            .execute()
        return result.count or 0
    except:
        return -1


def fetch_products_without_embeddings(
    client: Client,
    batch_size: int = 32,
    skip_existing: bool = True,
) -> List[Dict]:
    """
    Fetch next batch of products that need embeddings.
    
    Always fetches from offset 0 since processed products drop out
    of the IS NULL filter (same fix as normalize_products.py).
    """
    try:
        query = client.table('product_sources').select(
            'id, raw_data, image_urls, image_hash, embedding'
        )
        if skip_existing:
            query = query.is_('embedding', 'null')
        result = query.range(0, batch_size - 1).execute()
        
        return result.data
    except Exception as e:
        logger.error(f"Error fetching products: {e}")
        return []


def generate_and_save_embeddings(
    client: Client,
    embedder: FashionCLIPEmbedder,
    products: List[Dict]
) -> Dict[str, int]:
    """
    Generate embeddings for a batch of products and save to database.
    
    Extracts image URLs from raw_data['image'], generates CLIP embeddings,
    and also populates the image_urls column.
    """
    success_count = 0
    error_count = 0
    skipped_count = 0
    
    for product in products:
        try:
            product_id = product['id']
            
            # Get image URLs: try image_urls column first, then extract from raw_data
            image_urls = product.get('image_urls') or []
            if not image_urls:
                image_urls = extract_image_urls(product.get('raw_data', {}))
            
            if not image_urls:
                skipped_count += 1
                continue
            
            # Try multiple image URLs as fallback (up to 3)
            result = None
            used_url_idx = 0
            for idx, image_url in enumerate(image_urls[:3]):
                result = embedder.generate_embedding_from_url(image_url, return_hash=True)
                if result['success']:
                    used_url_idx = idx
                    break
                else:
                    if idx < min(len(image_urls), 3) - 1:
                        logger.debug(f"URL {idx+1} failed for {product_id[:8]}, trying next...")
            
            if not result or not result['success']:
                logger.warning(f"All image URLs failed for {product_id[:8]}")
                error_count += 1
                continue
            
            # Convert embedding to list for JSON storage
            embedding_list = result['embedding'].tolist()

            # Skip recompute if image hash unchanged and embedding already exists.
            if product.get("embedding") is not None and product.get("image_hash") == result.get("image_hash"):
                skipped_count += 1
                continue
            
            # Update database - also populate image_urls column
            update_data = {
                'embedding': embedding_list,
                'image_hash': result['image_hash'],
                'image_urls': image_urls,
                'model_version': embedder.MODEL_NAME,
                'embedding_model_version': EMBEDDING_MODEL_VERSION,
                'embedding_pipeline_version': EMBEDDING_PIPELINE_VERSION,
                'embedding_computed_at': datetime_now_iso(),
            }
            
            client.table('product_sources')\
                .update(update_data)\
                .eq('id', product_id)\
                .execute()

            try:
                client.table("fact_provenance").insert({
                    "product_id": None,
                    "fact_type": "image_embedding",
                    "source": "fashionclip",
                    "source_url": image_urls[used_url_idx] if image_urls else None,
                    "confidence": 0.95,
                    "model_version": EMBEDDING_MODEL_VERSION,
                    "pipeline_version": EMBEDDING_PIPELINE_VERSION,
                    "computed_at": datetime_now_iso(),
                    "metadata": {"product_source_id": product_id, "image_hash": result.get("image_hash")},
                }).execute()
            except Exception:
                pass
            
            success_count += 1
                
        except Exception as e:
            logger.error(f"Error processing product {product.get('id', '?')[:8]}: {e}")
            error_count += 1
    
    return {
        'success': success_count,
        'errors': error_count,
        'skipped': skipped_count
    }


def main():
    parser = argparse.ArgumentParser(description='Generate product embeddings')
    parser.add_argument('--batch-size', type=int, default=16, help='Batch size for DB fetch (default: 16)')
    parser.add_argument('--limit', type=int, default=None, help='Maximum number of products to process')
    parser.add_argument('--skip-existing', action='store_true', help='Skip products with existing embeddings')
    parser.add_argument('--device', type=str, default=None, help='Device: cuda, mps, or cpu')
    
    args = parser.parse_args()
    
    logger.info("🚀 Starting embedding generation...")
    logger.info(f"Batch size: {args.batch_size}")
    if args.limit:
        logger.info(f"Limit: {args.limit}")
    
    # Initialize
    client = get_supabase_client()

    # Get initial count of products needing embeddings
    remaining = get_remaining_count(client)
    total_to_process = min(remaining, args.limit) if args.limit else remaining
    logger.info(f"Products needing embeddings: {remaining}")
    
    logger.info("Loading FashionCLIP model...")
    embedder = FashionCLIPEmbedder(device=args.device)
    
    total_success = 0
    total_errors = 0
    total_skipped = 0
    start_time = time.time()
    batch_num = 0
    consecutive_skip_batches = 0  # Track batches where everything was skipped (no images)
    
    while True:
        batch_num += 1
        
        # Fetch batch - always offset 0 since processed products drop out of IS NULL filter
        products = fetch_products_without_embeddings(client, args.batch_size, skip_existing=args.skip_existing)
        
        if not products:
            logger.info("No more products to process")
            break
        
        # Generate embeddings
        stats = generate_and_save_embeddings(client, embedder, products)
        total_success += stats['success']
        total_errors += stats['errors']
        total_skipped += stats['skipped']
        
        total_elapsed = time.time() - start_time
        total_done = total_success + total_errors + total_skipped
        
        # Calculate progress and ETA
        products_per_sec = total_success / total_elapsed if total_elapsed > 0 else 0
        pct = (total_done / total_to_process * 100) if total_to_process > 0 else 0
        remaining_products = total_to_process - total_done
        eta_secs = remaining_products / products_per_sec if products_per_sec > 0 else 0
        eta_mins = eta_secs / 60
        
        logger.info(
            f"Batch {batch_num}: +{stats['success']} ok, +{stats['errors']} err, "
            f"+{stats['skipped']} skipped | {total_done}/{total_to_process} ({pct:.1f}%) "
            f"| {products_per_sec:.1f}/sec | ETA: {eta_mins:.0f} min"
        )
        
        # Check limit
        if args.limit and total_done >= args.limit:
            logger.info(f"Reached limit of {args.limit} products")
            break
        
        # Detect infinite loop: if entire batch was skipped (no images found),
        # these products will never get embeddings. Stop after 2 such batches.
        batch_all_skipped = (stats['success'] == 0 and stats['errors'] == 0 and stats['skipped'] > 0)
        if batch_all_skipped:
            consecutive_skip_batches += 1
            if consecutive_skip_batches >= 2:
                logger.info(f"All remaining {total_skipped} products have no images. Stopping.")
                break
        else:
            consecutive_skip_batches = 0
        
        # Safety: stop if entire batch had only errors
        if stats['success'] == 0 and stats['errors'] == len(products):
            logger.error("Entire batch failed! Stopping to avoid infinite loop.")
            break
    
    # Summary
    total_elapsed = time.time() - start_time
    elapsed_mins = total_elapsed / 60
    
    logger.info("\n" + "="*60)
    logger.info("📊 EMBEDDING GENERATION COMPLETE")
    logger.info("="*60)
    logger.info(f"✅ Successfully generated: {total_success}")
    logger.info(f"❌ Errors: {total_errors}")
    logger.info(f"⊙ Skipped (no images): {total_skipped}")
    logger.info(f"📈 Total processed: {total_success + total_errors + total_skipped}")
    logger.info(f"⏱  Time: {elapsed_mins:.1f} minutes")
    if total_success > 0:
        logger.info(f"⚡ Speed: {total_success / total_elapsed:.1f} products/sec")
    logger.info("="*60)


def datetime_now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    main()
