#!/usr/bin/env python3
"""
Product Normalization Script

Normalizes product data in product_sources table:
- Clean titles (remove noise words, fit descriptors)
- Map colors to standard names
- Extract numeric prices

Usage:
    python3 normalize_products.py --batch-size 100 --limit 1000
"""

import os
import sys
import argparse
from typing import List, Dict
from dotenv import load_dotenv
from supabase import create_client, Client
from worker.data_normalizer import DataNormalizer
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

load_dotenv()

NORMALIZATION_MODEL_VERSION = os.getenv("NORMALIZATION_MODEL_VERSION", "normalizer-v2")
NORMALIZATION_PIPELINE_VERSION = os.getenv("NORMALIZATION_PIPELINE_VERSION", "sprint13")


def get_supabase_client() -> Client:
    """Create Supabase client"""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    
    return create_client(url, key)


def fetch_unnormalized_products(client: Client, batch_size: int =  100, offset: int = 0) -> List[Dict]:
    """
    Fetch products that haven't been normalized yet.
    
    Args:
        client: Supabase client
        batch_size: Number of products to fetch
        offset: Offset for pagination
        
    Returns:
        List of product_sources records
    """
    try:
        # Fetch products where normalized fields are absent.
        result = client.table('product_sources')\
            .select('id, raw_data, source, canonical_url')\
            .is_('normalized_title', 'null')\
            .range(offset, offset + batch_size - 1)\
            .execute()
        
        return result.data
    except Exception as e:
        logger.error(f"Error fetching products: {e}")
        return []


def normalize_batch(
    client: Client,
    products: List[Dict],
    normalizer: DataNormalizer
) -> Dict[str, int]:
    """
    Normalize a batch of products and update database.
    
    Args:
        client: Supabase client
        products: List of product records
        normalizer: DataNormalizer instance
        
    Returns:
        Dict with success/error counts
    """
    success_count = 0
    error_count = 0
    
    for product in products:
        try:
            # Normalize the product
            normalized = normalizer.normalize_product(product)
            
            # Update database
            update_data = {
                'normalized_title': normalized['normalized_title'],
                'normalized_color': normalized['normalized_color'],
                'normalized_price': float(normalized['normalized_price']) if normalized['normalized_price'] else None,
                'normalized_currency': normalized['normalized_currency'],
                'normalized_model_version': NORMALIZATION_MODEL_VERSION,
                'pipeline_version': NORMALIZATION_PIPELINE_VERSION,
                'processed_at': os.getenv("FORCE_PROCESSED_AT"),
            }
            if not update_data["processed_at"]:
                update_data["processed_at"] = datetime_now_iso()
            
            client.table('product_sources')\
                .update(update_data)\
                .eq('id', product['id'])\
                .execute()

            try:
                client.table("fact_provenance").insert({
                    "product_id": None,
                    "fact_type": "normalization",
                    "source": "normalizer",
                    "source_url": product.get("canonical_url"),
                    "confidence": 0.95,
                    "model_version": NORMALIZATION_MODEL_VERSION,
                    "pipeline_version": NORMALIZATION_PIPELINE_VERSION,
                    "computed_at": datetime_now_iso(),
                    "metadata": {"product_source_id": product["id"], "source": product.get("source")},
                }).execute()
            except Exception:
                pass
            
            success_count += 1
            
            if success_count % 10 == 0:
                logger.info(f"Normalized {success_count} products...")
                
        except Exception as e:
            logger.error(f"Error normalizing product {product.get('id')}: {e}")
            error_count += 1
    
    return {
        'success': success_count,
        'errors': error_count
    }


def main():
    parser = argparse.ArgumentParser(description='Normalize product data')
    parser.add_argument('--batch-size', type=int, default=100, help='Batch size for processing')
    parser.add_argument('--limit', type=int, default=None, help='Maximum number of products to process')
    parser.add_argument('--offset', type=int, default=0, help='Starting offset')
    
    args = parser.parse_args()
    
    logger.info("🚀 Starting product normalization...")
    logger.info(f"Batch size: {args.batch_size}")
    if args.limit:
        logger.info(f"Limit: {args.limit}")
    
    # Initialize
    client = get_supabase_client()
    normalizer = DataNormalizer()
    
    total_success = 0
    total_errors = 0
    offset = args.offset
    
    while True:
        # Fetch batch - always use offset 0 because processed products
        # drop out of the IS NULL filter, so the result set shrinks each batch
        products = fetch_unnormalized_products(client, args.batch_size, 0)
        
        if not products:
            logger.info("No more products to normalize")
            break
        
        logger.info(f"Processing batch of {len(products)} products (total so far: {total_success + total_errors})")
        
        # Normalize batch
        stats = normalize_batch(client, products, normalizer)
        total_success += stats['success']
        total_errors += stats['errors']
        
        logger.info(f"Batch complete - Success: {stats['success']}, Errors: {stats['errors']}")
        
        # Check limit
        if args.limit and (total_success + total_errors) >= args.limit:
            logger.info(f"Reached limit of {args.limit} products")
            break
        
        # If batch had errors only (no successes), we might be stuck
        if stats['success'] == 0 and stats['errors'] > 0:
            logger.warning("Batch had only errors, stopping to avoid infinite loop")
            break
    
    # Summary
    logger.info("\n" + "="*60)
    logger.info("📊 NORMALIZATION COMPLETE")
    logger.info("="*60)
    logger.info(f"✅ Successfully normalized: {total_success}")
    logger.info(f"❌ Errors: {total_errors}")
    logger.info(f"📈 Total processed: {total_success + total_errors}")
    logger.info("="*60)


def datetime_now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    main()
