import scrapy
import json
from urllib.parse import urlparse
from datetime import datetime
from supabase import create_client
import os
from dotenv import load_dotenv
import sentry_sdk
from worker.gender_inference import infer_gender

load_dotenv()

class ShopifySpider(scrapy.Spider):
    """
    Generic spider for ANY Shopify store
    
    Usage:
        scrapy crawl shopify -a store_domain=everlane.com -a store_name=everlane
        scrapy crawl shopify -a store_domain=thereformation.com -a store_name=reformation
    """
    name = "shopify"
    
    custom_settings = {
        'DOWNLOAD_DELAY': 1.0,  # Polite crawling (1 req/sec)
        'CONCURRENT_REQUESTS': 1,
        'USER_AGENT': 'Mozilla/5.0 (compatible; AIStylistBot/1.0; +https://ai-stylist.app/bot)',
        'ROBOTSTXT_OBEY': True,
        'ITEM_PIPELINES': {
            'worker.scrapers.pipelines.SupabasePipeline': 300,
        },
    }
    
    def __init__(self, store_domain=None, store_name=None, max_pages=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        self.store_domain = store_domain or "everlane.com"
        self.store_name = store_name or "everlane"
        self.max_pages = int(max_pages) if max_pages else None
        
        # Shopify products API endpoint
        self.api_url = f"https://{self.store_domain}/products.json"
        
        # Error tracking
        self.error_count = 0
        self.total_count = 0
        self.success_count = 0
        self.pages_scraped = 0
        
        # Database connection for config
        self.supabase = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_KEY")
        )
        self.enabled = True
        try:
            cfg = (
                self.supabase.table("scrape_sources")
                .select("enabled,rate_limit")
                .eq("domain", self.store_domain)
                .limit(1)
                .execute()
            )
            row = (cfg.data or [None])[0]
            if row:
                self.enabled = bool(row.get("enabled", True))
                rate = row.get("rate_limit")
                if rate and float(rate) > 0:
                    self.custom_settings["DOWNLOAD_DELAY"] = max(0.05, 1.0 / float(rate))
        except Exception:
            pass
        
        self.logger.info(f"🏪 Shopify Spider initialized for {self.store_name} ({self.store_domain})")
        
    def start_requests(self):
        """Paginate through Shopify products API"""
        if not self.enabled:
            self.logger.warning(f"⚠️ Spider disabled for domain={self.store_domain} in scrape_sources")
            return
        page = 1
        
        while True:
            # Stop if max_pages limit reached
            if self.max_pages and page > self.max_pages:
                self.logger.info(f"✋ Reached max_pages limit ({self.max_pages})")
                break
            
            url = f"{self.api_url}?limit=250&page={page}"
            yield scrapy.Request(
                url,
                callback=self.parse,
                meta={'page': page},
                errback=self.handle_error
            )
            
            page += 1
            
    def parse (self, response):
        """Parse Shopify JSON response"""
        page = response.meta['page']
        self.pages_scraped += 1
        
        try:
            data = json.loads(response.text)
            products = data.get('products', [])
            
            # No more products = end pagination
            if not products:
                self.logger.info(f"✅ Page {page} empty - finished scraping {self.store_name}")
                raise scrapy.exceptions.CloseSpider(f"No more products at page {page}")
            
            self.logger.info(f"📄 Page {page}: Found {len(products)} products")
            
            for product in products:
                self.total_count += 1
                try:
                    yield self.transform_product(product)
                    self.success_count += 1
                except Exception as e:
                    self.error_count += 1
                    self.logger.error(f"❌ Error transforming product {product.get('id')}: {str(e)}")
                    sentry_sdk.capture_exception(e)
                    
        except json.JSONDecodeError as e:
            self.error_count += 1
            self.logger.error(f"❌ Failed to parse JSON from page {page}: {str(e)}")
            sentry_sdk.capture_exception(e)
    
    def transform_product(self, product):
        """Transform Shopify JSON to our schema"""
        # Extract images
        images = [img['src'] for img in product.get('images', [])]
        
        # Get vendor (brand)
        vendor = product.get('vendor', self.store_name.title())
        
        # Build JSON-LD compatible format
        product_data = {
            '@type': 'Product',
            'name': product['title'],
            'brand': {'@type': 'Brand', 'name': vendor},
            'productID': str(product['id']),
            'image': images,
            'offers': self.extract_offers(product),
            'category': product.get('product_type', 'Clothing'),
            'description': self.clean_html(product.get('body_html', '')),
            'url': f"https://{self.store_domain}/products/{product['handle']}",
            '_shopify_metadata': {
                'handle': product['handle'],
                'tags': product.get('tags', []) if isinstance(product.get('tags'), list) else product.get('tags', '').split(','),
                'published_at': product.get('published_at'),
                'created_at': product.get('created_at'),
                'updated_at': product.get('updated_at')
            }
        }

        inferred_gender = infer_gender(
            raw_data=product_data,
            normalized_title=product.get('title', ''),
            canonical_url=product_data['url'],
            source=self.store_name,
        )
        product_data['gender'] = inferred_gender
        
        # Add rating if available
        if 'rating' in product:
            product_data['aggregateRating'] = {
                '@type': 'AggregateRating',
                'ratingValue': product['rating']
            }
        
        # Return in our pipeline format
        return {
            'source': self.store_name,
            'canonical_url': product_data['url'],
            'raw_data': product_data,
            'image_urls': images,
            'scraped_at': datetime.now().isoformat()
        }
    
    def extract_offers(self, product):
        """Extract all variants as separate offers"""
        offers = []
        
        for variant in product.get('variants', []):
            # Determine availability
            available = variant.get('available', False)
            inventory_qty = variant.get('inventory_quantity', 0)
            
            if available and inventory_qty > 0:
                availability = 'https://schema.org/InStock'
            elif available:
                availability = 'https://schema.org/LimitedAvailability'
            else:
                availability = 'https://schema.org/OutOfStock'
            
            offers.append({
                '@type': 'Offer',
                'price': variant['price'],
                'priceCurrency': 'USD',
                'availability': availability,
                'sku': variant.get('sku', ''),
                'name': variant.get('title', ''),
                'variantID': str(variant['id']),
                'inventoryLevel': inventory_qty
            })
        
        return offers
    
    def clean_html(self, html_text):
        """Remove HTML tags from description"""
        if not html_text:
            return ""
        
        # Simple HTML tag removal (can use BeautifulSoup for better cleaning)
        import re
        clean_text = re.sub('<[^<]+?>', '', html_text)
        clean_text = re.sub(r'\s+', ' ', clean_text).strip()
        return clean_text[:500]  # Limit to 500 chars
    
    def handle_error(self, failure):
        """Handle request errors"""
        self.error_count += 1
        self.logger.error(f"❌ Request failed: {failure.value}")
        sentry_sdk.capture_exception(failure.value)
    
    def closed(self, reason):
        """Called when spider closes"""
        error_rate = self.error_count / max(self.total_count, 1) * 100
        
        self.logger.info(f"""
        ╔════════════════════════════════════════╗
        ║  SHOPIFY SPIDER SUMMARY                ║
        ║  Store: {self.store_name[:28]:<28} ║
        ╠════════════════════════════════════════╣
        ║  Pages Scraped:  {self.pages_scraped:>21} ║
        ║  Total Products: {self.total_count:>21} ║
        ║  Successful:     {self.success_count:>21} ║
        ║  Errors:         {self.error_count:>21} ║
        ║  Error Rate:     {error_rate:>20.1f}% ║
        ║  Reason:         {reason[:20]:>21} ║
        ╚════════════════════════════════════════╝
        """)
        
        # Update scrape_sources table
        try:
            self.supabase.table("scrape_sources")\
                .upsert({
                    "domain": self.store_domain,
                    "enabled": True,
                    "last_scrape_at": datetime.now().isoformat(),
                    "rate_limit": 1.0
                })\
                .execute()
        except Exception as e:
            self.logger.error(f"Failed to update scrape_sources: {str(e)}")
