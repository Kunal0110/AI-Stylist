#!/usr/bin/env python3
"""
FAISS Index Builder

Fetches all product embeddings from Supabase and builds a FAISS IVF index
for fast approximate nearest-neighbor similarity search.

Saves:
  - ml/faiss_index.bin   — the FAISS index
  - ml/product_ids.npy   — maps FAISS row index → product UUID

Usage:
    ./venv/bin/python3 build_faiss_index.py
    ./venv/bin/python3 build_faiss_index.py --output-dir ml/
"""

import os
import argparse
import numpy as np
import faiss
import json
import logging
from dotenv import load_dotenv
from supabase import create_client, Client

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

load_dotenv()

EMBEDDING_DIM = 512
BATCH_SIZE = 1000  # Fetch embeddings in pages


def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_SERVICE_KEY")
    return create_client(url, key)


def fetch_all_embeddings(client: Client):
    """
    Fetch all product embeddings from Supabase in batches.
    Returns (embeddings np.ndarray, product_ids list)
    """
    embeddings = []
    product_ids = []
    offset = 0

    logger.info("Fetching embeddings from database...")
    while True:
        result = client.table('product_sources') \
            .select('id, embedding') \
            .not_.is_('embedding', 'null') \
            .range(offset, offset + BATCH_SIZE - 1) \
            .execute()

        if not result.data:
            break

        for row in result.data:
            emb = row['embedding']
            # Supabase returns pgvector as a string "[0.1, 0.2, ...]" or list
            if isinstance(emb, str):
                emb = json.loads(emb)
            embeddings.append(np.array(emb, dtype=np.float32))
            product_ids.append(row['id'])

        logger.info(f"  Fetched {len(product_ids)} embeddings...")

        if len(result.data) < BATCH_SIZE:
            break
        offset += BATCH_SIZE

    logger.info(f"Total embeddings fetched: {len(product_ids)}")
    return np.vstack(embeddings), product_ids


def build_index(embeddings: np.ndarray) -> faiss.Index:
    """
    Build a FAISS IVFFlat index for approximate nearest neighbour search.

    For ~7k vectors IVFFlat with 100 clusters gives a good speed/recall trade-off.
    For bigger datasets (>100k) consider IndexIVFPQ.
    """
    n, d = embeddings.shape
    logger.info(f"Building FAISS index for {n} vectors of dim {d}...")

    # Number of clusters — rule of thumb: sqrt(n) to 4*sqrt(n)
    nlist = max(50, int(np.sqrt(n)))
    logger.info(f"Using {nlist} IVF clusters")

    quantizer = faiss.IndexFlatIP(d)          # Inner product (cosine on L2-normalised vecs)
    index = faiss.IndexIVFFlat(quantizer, d, nlist, faiss.METRIC_INNER_PRODUCT)

    # Training
    logger.info("Training index...")
    index.train(embeddings)

    # Adding vectors
    logger.info("Adding vectors to index...")
    index.add(embeddings)

    # Set nprobe — how many clusters to check at query time (speed vs recall)
    index.nprobe = min(10, nlist)

    logger.info(f"Index built: {index.ntotal} vectors")
    return index


def test_search(index: faiss.Index, embeddings: np.ndarray, product_ids: list):
    """Quick smoke test — search for the nearest neighbours of the first product."""
    logger.info("\n--- Similarity Search Smoke Test ---")
    query = embeddings[0:1]  # First product
    distances, indices = index.search(query, k=6)

    logger.info(f"Query product: {product_ids[0]}")
    logger.info("Top 5 similar products:")
    for rank, (idx, dist) in enumerate(zip(indices[0][1:], distances[0][1:]), 1):
        logger.info(f"  #{rank}  product_id={product_ids[idx]}  similarity={dist:.4f}")


def main():
    parser = argparse.ArgumentParser(description='Build FAISS index from product embeddings')
    parser.add_argument('--output-dir', type=str, default='ml', help='Directory to save index files')
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    index_path = os.path.join(args.output_dir, 'faiss_index.bin')
    ids_path = os.path.join(args.output_dir, 'product_ids.npy')

    client = get_supabase_client()

    # Fetch all embeddings
    embeddings, product_ids = fetch_all_embeddings(client)

    if len(product_ids) == 0:
        logger.error("No embeddings found in database! Run generate_embeddings.py first.")
        return

    # Build index
    index = build_index(embeddings)

    # Save index
    faiss.write_index(index, index_path)
    logger.info(f"Saved FAISS index → {index_path}")

    # Save product ID mapping
    np.save(ids_path, np.array(product_ids))
    logger.info(f"Saved product ID map → {ids_path}")

    # Smoke test
    test_search(index, embeddings, product_ids)

    logger.info("\n" + "="*60)
    logger.info("✅ FAISS INDEX BUILD COMPLETE")
    logger.info("="*60)
    logger.info(f"  Indexed products : {index.ntotal}")
    logger.info(f"  Index file       : {index_path}")
    logger.info(f"  ID mapping file  : {ids_path}")
    logger.info("="*60)


if __name__ == "__main__":
    main()
