"""
FashionCLIP Embedding Generator

Generates 512-dimensional visual embeddings for product images using FashionCLIP.
Includes image downloading, hashing for deduplication, and batch processing.
"""

import os
import hashlib
import requests
import numpy as np
import imagehash
from PIL import Image
from io import BytesIO
from typing import Optional, List, Dict
import torch
from transformers import CLIPProcessor, CLIPModel
import logging

logger = logging.getLogger(__name__)


class FashionCLIPEmbedder:
    """Generate visual embeddings using FashionCLIP model"""
    
    # Model configuration
    MODEL_NAME = "patrickjohncyh/fashion-clip"
    EMBEDDING_DIM = 512
    MAX_IMAGE_SIZE = 224  # Standard CLIP input size
    
    def __init__(self, device: str = None):
        """
        Initialize FashionCLIP embedder.
        
        Args:
            device: 'cuda', 'mps', or 'cpu'. Auto-detects if None.
        """
        # Auto-detect best available device
        if device is None:
            if torch.cuda.is_available():
                device = 'cuda'
            elif torch.backends.mps.is_available():
                device = 'mps'
            else:
                device = 'cpu'
        
        self.device = torch.device(device)
        logger.info(f"Using device: {self.device}")
        
        # Load model and processor
        logger.info(f"Loading FashionCLIP model: {self.MODEL_NAME}")
        self.model = CLIPModel.from_pretrained(self.MODEL_NAME).to(self.device)
        self.processor = CLIPProcessor.from_pretrained(self.MODEL_NAME)
        
        # Set model to evaluation mode
        self.model.eval()
        
        logger.info("FashionCLIP model loaded successfully")
    
    def download_image(self, url: str, timeout: int = 10, max_retries: int = 2) -> Optional[Image.Image]:
        """
        Download image from URL with retry logic.
        Skips retries for 4xx client errors (e.g. 404 Not Found).
        """
        for attempt in range(max_retries):
            try:
                response = requests.get(
                    url,
                    timeout=timeout,
                    headers={'User-Agent': 'Mozilla/5.0 (compatible; AIStylistBot/1.0)'}
                )
                response.raise_for_status()
                
                # Load image from bytes
                image = Image.open(BytesIO(response.content))
                
                # Convert to RGB if needed (handle RGBA, grayscale, etc.)
                if image.mode != 'RGB':
                    image = image.convert('RGB')
                
                return image
                
            except requests.exceptions.HTTPError as e:
                # Don't retry 4xx errors (404, 403, etc.) - they won't change
                if e.response is not None and 400 <= e.response.status_code < 500:
                    return None
                logger.warning(f"Attempt {attempt + 1}/{max_retries} failed for {url}: {e}")
            except Exception as e:
                logger.warning(f"Attempt {attempt + 1}/{max_retries} failed for {url}: {e}")
                if attempt == max_retries - 1:
                    return None
        
        return None
    
    def compute_image_hash(self, image: Image.Image) -> str:
        """
        Compute perceptual hash of image for deduplication.
        
        Args:
            image: PIL Image object
            
        Returns:
            Hexadecimal hash string
        """
        # Use average hash (simple and fast)
        hash_obj = imagehash.average_hash(image, hash_size=8)
        return str(hash_obj)
    
    def compute_sha256(self, image_bytes: bytes) -> str:
        """
        Compute SHA-256 hash of image bytes.
        
        Args:
            image_bytes: Raw image bytes
            
        Returns:
            Hexadecimal hash string
        """
        return hashlib.sha256(image_bytes).hexdigest()
    
    def generate_embedding(self, image: Image.Image) -> np.ndarray:
        """
        Generate 512-d embedding for a single image.
        
        Args:
            image: PIL Image object
            
        Returns:
            NumPy array of shape (512,) with float32 dtype
        """
        try:
            # Preprocess image
            inputs = self.processor(images=image, return_tensors="pt")
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            
            # Generate embedding (no gradient computation needed)
            with torch.no_grad():
                image_features = self.model.get_image_features(**inputs)
                
                # Normalize embedding (unit vector)
                image_features = image_features / image_features.norm(p=2, dim=-1, keepdim=True)
                
                # Convert to numpy
                embedding = image_features.cpu().numpy().flatten()
            
            return embedding.astype(np.float32)
            
        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            raise
    
    def generate_embedding_from_url(
        self, 
        url: str,
        return_hash: bool = True
    ) -> Dict:
        """
        Download image and generate embedding in one shot.
        
        Args:
            url: Image URL
            return_hash: Whether to compute and return perceptual hash
            
        Returns:
            Dict with keys:
                - 'embedding': np.ndarray of shape (512,)
                - 'image_hash': str perceptual hash (if return_hash=True)
                - 'success': bool
                - 'error': str (if success=False)
        """
        # Download image
        image = self.download_image(url)
        
        if image is None:
            return {
                'success': False,
                'error': f'Failed to download image from {url}',
                'embedding': None,
                'image_hash': None
            }
        
        try:
            # Generate embedding
            embedding = self.generate_embedding(image)
            
            # Compute hash if requested
            image_hash = None
            if return_hash:
                image_hash = self.compute_image_hash(image)
            
            return {
                'success': True,
                'embedding': embedding,
                'image_hash': image_hash,
                'error': None
            }
            
        except Exception as e:
            return {
                'success': False,
                'error': str(e),
                'embedding': None,
                'image_hash': None
            }
    
    def generate_batch_embeddings(
        self,
        images: List[Image.Image]
    ) -> np.ndarray:
        """
        Generate embeddings for a batch of images efficiently.
        
        Args:
            images: List of PIL Image objects
            
        Returns:
            NumPy array of shape (n, 512) with float32 dtype
        """
        try:
            # Preprocess batch
            inputs = self.processor(images=images, return_tensors="pt", padding=True)
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            
            # Generate embeddings
            with torch.no_grad():
                image_features = self.model.get_image_features(**inputs)
                
                # Normalize embeddings
                image_features = image_features / image_features.norm(p=2, dim=-1, keepdim=True)
                
                # Convert to numpy
                embeddings = image_features.cpu().numpy()
            
            return embeddings.astype(np.float32)
            
        except Exception as e:
            logger.error(f"Error generating batch embeddings: {e}")
            raise
    
    def generate_batch_from_urls(
        self,
        urls: List[str],
        batch_size: int = 32,
        return_hashes: bool = True
    ) -> List[Dict]:
        """
        Download multiple images and generate embeddings in batches.
        
        Args:
            urls: List of image URLs
            batch_size: Number of images to process at once
            return_hashes: Whether to compute perceptual hashes
            
        Returns:
            List of dicts, one per URL, with keys:
                - 'url': str
                - 'embedding': np.ndarray or None
                - 'image_hash': str or None
                - 'success': bool
                - 'error': str or None
        """
        results = []
        
        # Process in batches
        for i in range(0, len(urls), batch_size):
            batch_urls = urls[i:i+batch_size]
            batch_images = []
            batch_indices = []
            
            # Download images for this batch
            for j, url in enumerate(batch_urls):
                image = self.download_image(url)
                if image is not None:
                    batch_images.append(image)
                    batch_indices.append(i + j)
                else:
                    results.append({
                        'url': url,
                        'success': False,
                        'error': 'Download failed',
                        'embedding': None,
                        'image_hash': None
                    })
            
            # Generate embeddings for successful downloads
            if batch_images:
                try:
                    embeddings = self.generate_batch_embeddings(batch_images)
                    
                    # Process results
                    for idx, (image, embedding) in enumerate(zip(batch_images, embeddings)):
                        image_hash = None
                        if return_hashes:
                            image_hash = self.compute_image_hash(image)
                        
                        original_idx = batch_indices[idx]
                        results.insert(original_idx, {
                            'url': urls[original_idx],
                            'success': True,
                            'embedding': embedding,
                            'image_hash': image_hash,
                            'error': None
                        })
                        
                except Exception as e:
                    # If batch processing fails, fall back to individual
                    logger.warning(f"Batch processing failed, falling back to individual: {e}")
                    for image, url in zip(batch_images, [urls[i] for i in batch_indices]):
                        try:
                            embedding = self.generate_embedding(image)
                            image_hash = None
                            if return_hashes:
                                image_hash = self.compute_image_hash(image)
                            
                            results.append({
                                'url': url,
                                'success': True,
                                'embedding': embedding,
                                'image_hash': image_hash,
                                'error': None
                            })
                        except Exception as e2:
                            results.append({
                                'url': url,
                                'success': False,
                                'error': str(e2),
                                'embedding': None,
                                'image_hash': None
                            })
        
        return results


# Convenience function
def create_embedder(device: str = None) -> FashionCLIPEmbedder:
    """Create and return a FashionCLIPEmbedder instance"""
    return FashionCLIPEmbedder(device=device)
