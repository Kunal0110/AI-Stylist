"""
Data Normalization Module

Cleans and standardizes product data from product_sources table.
Handles title cleaning, color mapping, and price extraction.
"""

import re
from typing import Dict, Tuple, Optional
from decimal import Decimal


class DataNormalizer:
    """Normalizes raw product data for consistency"""
    
    # Words to remove from product titles
    NOISE_WORDS = {
        'new', 'sale', 'clearance', 'limited edition', 'exclusive',
        'hot', 'trending', 'popular', 'bestseller', 'best seller',
        'on sale', 'markdown', 'reduced', 'discount'
    }
    
    # Fit descriptors to remove (we'll extract these separately later)
    FIT_DESCRIPTORS = {
        'slim fit', 'regular fit', 'relaxed fit', 'loose fit', 'tailored fit',
        'athletic fit', 'classic fit', 'modern fit', 'oversized', 'fitted',
        'tight', 'loose', 'baggy', 'cropped', 'long', 'short'
    }
    
    # Color name mappings (fancy → standard)
    COLOR_MAP = {
        # Blues
        'midnight': 'blue', 'navy': 'blue', 'cobalt': 'blue',
        'sapphire': 'blue', 'cerulean': 'blue', 'azure': 'blue',
        'indigo': 'blue', 'denim': 'blue', 'ocean': 'blue',
        
        # Whites/Creams
        'ivory': 'white', 'cream': 'white', 'ecru': 'white',
        'bone': 'white', 'pearl': 'white', 'eggshell': 'white',
        
        # Grays
        'charcoal': 'gray', 'slate': 'gray', 'ash': 'gray',
        'stone': 'gray', 'graphite': 'gray', 'pewter': 'gray',
        'silver': 'gray', 'dove': 'gray',
        
        # Blacks
        'onyx': 'black', 'jet': 'black', 'ebony': 'black',
        
        # Browns
        'chocolate': 'brown', 'mocha': 'brown', 'espresso': 'brown',
        'chestnut': 'brown', 'cognac': 'brown', 'tan': 'brown',
        'camel': 'brown', 'sand': 'beige', 'khaki': 'beige',
        
        # Reds
        'burgundy': 'red', 'wine': 'red', 'crimson': 'red',
        'ruby': 'red', 'maroon': 'red', 'rust': 'red',
        
        # Greens
        'olive': 'green', 'forest': 'green', 'emerald': 'green',
        'sage': 'green', 'mint': 'green', 'lime': 'green',
        
        # Pinks
        'blush': 'pink', 'rose': 'pink', 'coral': 'pink',
        'salmon': 'pink', 'fuchsia': 'pink', 'magenta': 'pink',
        
        # Purples
        'lavender': 'purple', 'violet': 'purple', 'plum': 'purple',
        'mauve': 'purple', 'lilac': 'purple',
        
        # Yellows
        'mustard': 'yellow', 'gold': 'yellow', 'amber': 'yellow',
        'honey': 'yellow',
        
        # Oranges
        'terracotta': 'orange', 'copper': 'orange', 'burnt orange': 'orange',
    }
    
    def normalize_title(self, raw_title: str) -> str:
        """
        Clean product title by removing noise words and fit descriptors.
        
        Examples:
            "NEW Men's Slim Fit Jeans - Midnight" → "Men's Jeans"
            "Women's T-Shirt (SALE)" → "Women's T-Shirt"
            "Hot Item! Classic Fit Button Down - White" → "Button Down"
        
        Args:
            raw_title: Original product title from scraper
            
        Returns:
            Cleaned title with noise removed
        """
        if not raw_title:
            return ""
        
        title = raw_title
        
        # FIRST: Remove content after dash (colors/variants/sale text)
        # Do this BEFORE removing noise words to avoid orphaned dashes
        title = re.sub(r'\s*[-–—]\s+\w+.*?$', '', title)
        
        # Remove noise words (case-insensitive)
        for word in self.NOISE_WORDS:
            # Use word boundaries to avoid partial matches
            title = re.sub(rf'\b{re.escape(word)}\b', '', title, flags=re.IGNORECASE)
        
        # Remove fit descriptors
        for descriptor in self.FIT_DESCRIPTORS:
            title = re.sub(rf'\b{re.escape(descriptor)}\b', '', title, flags=re.IGNORECASE)
        
        # Remove parentheses content
        title = re.sub(r'\s*\([^)]*\)', '', title)
        
        # Remove bracket content
        title = re.sub(r'\s*\[[^\]]*\]', '', title)
        
        # Clean up extra whitespace
        title = re.sub(r'\s+', ' ', title).strip()
        
        # Smart capitalize: preserve contractions like "Men's" and hyphens like "T-Shirt"
        words = title.split()
        capitalized_words = []
        for word in words:
            # Handle contractions (e.g., "men's" -> "Men's")
            if "'" in word:
                parts = word.split("'")
                capitalized = "'".join([parts[0].capitalize()] + [p.lower() for p in parts[1:]])
                capitalized_words.append(capitalized)
            # Handle hyphenated words (e.g., "t-shirt" -> "T-Shirt")
            elif "-" in word:
                parts = word.split("-")
                capitalized = "-".join([p.capitalize() for p in parts])
                capitalized_words.append(capitalized)
            else:
                capitalized_words.append(word.capitalize())
        
        title = " ".join(capitalized_words)
        
        return title
    
    def normalize_color(self, raw_color: str) -> str:
        """
        Map fancy color names to standard color categories.
        
        Examples:
            "Midnight" → "blue"
            "Ivory" → "white"
            "Charcoal" → "gray"
        
        Args:
            raw_color: Original color name from product
            
        Returns:
            Standardized color name (lowercase)
        """
        if not raw_color:
            return "unknown"
        
        color_lower = raw_color.lower().strip()
        
        # Direct mapping
        if color_lower in self.COLOR_MAP:
            return self.COLOR_MAP[color_lower]
        
        # Check if any mapped color is contained in the input
        for fancy, standard in self.COLOR_MAP.items():
            if fancy in color_lower:
                return standard
        
        # If it's already a standard color, return it
        standard_colors = {
            'black', 'white', 'gray', 'grey', 'blue', 'red', 'green',
            'yellow', 'orange', 'purple', 'pink', 'brown', 'beige', 'multicolor'
        }
        
        if color_lower in standard_colors:
            return color_lower
        
        # Check for multi-color patterns
        if '/' in color_lower or 'multi' in color_lower or 'print' in color_lower:
            return 'multicolor'
        
        # Default to the original if we can't map it
        return color_lower
    
    def extract_price(self, raw_data: Dict) -> Tuple[Optional[Decimal], str]:
        """
        Extract numeric price and currency from raw product data.
        
        Handles various formats:
            - "$49.99"
            - "49.99 USD"
            - "€45.00"
            - {"price": 49.99, "currency": "USD"}
        
        Args:
            raw_data: Raw JSON data from scraper
            
        Returns:
            Tuple of (price as Decimal, currency code)
            Returns (None, 'USD') if price cannot be extracted
        """
        currency = 'USD'  # Default
        price = None
        
        # Try to get from structured data first
        if isinstance(raw_data, dict):
            # Check for structured price field
            if 'price' in raw_data:
                try:
                    price = Decimal(str(raw_data['price']))
                except:
                    pass
            
            # Check for currency
            if 'currency' in raw_data:
                currency = raw_data['currency'].upper()
            
            # If we found price, return it
            if price is not None:
                return (price, currency)
            
            # Try offers array (common in JSON-LD)
            if 'offers' in raw_data:
                offers = raw_data['offers']
                if isinstance(offers, dict) and 'price' in offers:
                    try:
                        price = Decimal(str(offers['price']))
                        currency = offers.get('priceCurrency', 'USD').upper()
                        return (price, currency)
                    except:
                        pass
        
        # Try to extract from string format
        price_str = str(raw_data)
        
        # Extract currency symbol
        if '€' in price_str:
            currency = 'EUR'
        elif '£' in price_str:
            currency = 'GBP'
        elif '$' in price_str:
            currency = 'USD'
        
        # Extract numeric value
        # Match patterns like: $49.99, 49.99, 45,00
        match = re.search(r'[\$£€]?\s*(\d+[.,]\d{2})', price_str)
        if match:
            price_text = match.group(1).replace(',', '.')
            try:
                price = Decimal(price_text)
            except:
                pass
        
        return (price, currency)
    
    def normalize_product(self, product_source: Dict) -> Dict:
        """
        Normalize all fields for a product source record.
        
        Args:
            product_source: Record from product_sources table
            
        Returns:
            Dict with normalized fields: {
                'normalized_title': str,
                'normalized_color': str,
                'normalized_price': Decimal,
                'normalized_currency': str
            }
        """
        raw_data = product_source.get('raw_data', {})
        
        # Extract raw title (could be in different fields)
        raw_title = (
            raw_data.get('name') or 
            raw_data.get('title') or 
            product_source.get('normalized_title', '')
        )
        
        # Extract raw color
        raw_color = (
            raw_data.get('color') or
            raw_data.get('colour') or
            ''
        )
        
        # Normalize
        normalized_title = self.normalize_title(raw_title)
        normalized_color = self.normalize_color(raw_color)
        price, currency = self.extract_price(raw_data)
        
        return {
            'normalized_title': normalized_title,
            'normalized_color': normalized_color,
            'normalized_price': price,
            'normalized_currency': currency
        }


# Convenience function for single-field normalization
def normalize_title(raw_title: str) -> str:
    """Convenience function to normalize a title"""
    normalizer = DataNormalizer()
    return normalizer.normalize_title(raw_title)


def normalize_color(raw_color: str) -> str:
    """Convenience function to normalize a color"""
    normalizer = DataNormalizer()
    return normalizer.normalize_color(raw_color)


def extract_price(raw_data: Dict) -> Tuple[Optional[Decimal], str]:
    """Convenience function to extract price"""
    normalizer = DataNormalizer()
    return normalizer.extract_price(raw_data)
