import scrapy
import json
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from datetime import datetime
import robotexclusionrulesparser
from supabase import create_client
import os
from dotenv import load_dotenv
import sentry_sdk
from worker.gender_inference import infer_gender

load_dotenv()

class ZaraSpider(scrapy.Spider):
    name = "zara"
    allowed_domains = ["zara.com"]
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        # Load config from database
        self.supabase = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_KEY")
        )
        
        # Fetch scraper configuration
        try:
            config = self.supabase.table("scrape_sources")\
                .select("*")\
                .eq("domain", "zara.com")\
                .single()\
                .execute()
            
            self.config = config.data
            self.enabled = self.config["enabled"]
            self.rate_limit = self.config["rate_limit"]
            self.max_error_rate = float(self.config.get("max_error_rate") or 0.2)
            self.tripwire_enabled = bool(self.config.get("tripwire_enabled", True))
            
            self.logger.info(f"✅ Loaded config: enabled={self.enabled}, rate_limit={self.rate_limit}")
        except Exception as e:
            self.logger.error(f"❌ Failed to load config: {str(e)}")
            self.enabled = False
            self.rate_limit = 1.0
            self.max_error_rate = 0.2
            self.tripwire_enabled = True
        
        # Check robots.txt
        self.robot_parser = robotexclusionrulesparser.RobotExclusionRulesParser()
        try:
            self.robot_parser.fetch("https://www.zara.com/robots.txt")
            self.logger.info("✅ Loaded robots.txt")
        except Exception as e:
            self.logger.error(f"❌ Failed to load robots.txt: {str(e)}")
        
        # Error tracking (tripwire)
        self.error_count = 0
        self.total_count = 0
        self.success_count = 0
        
        # Start URLs (men's clothing)
        self.start_urls = [
            "https://www.zara.com/us/en/man-shirts-l855.html?v1=2278806",
            "https://www.zara.com/us/en/man-jeans-l676.html?v1=2278803",
            "https://www.zara.com/us/en/man-jackets-l1045.html?v1=2278802"
        ]
    
    def start_requests(self):
        """Check if spider is enabled before starting"""
        if not self.enabled:
            self.logger.warning("⚠️  Spider disabled in database config")
            return
        
        for url in self.start_urls:
            # Check robots.txt before crawling
            if self.robot_parser.is_allowed("*", url):
                yield scrapy.Request(url, callback=self.parse_listing)
            else:
                self.logger.warning(f"🚫 Blocked by robots.txt: {url}")
    
    def parse_listing(self, response):
        """Parse listing page, extract product URLs"""
        # Extract product links
        product_links = response.css('a.product-link::attr(href)').getall()
        
        if not product_links:
            # Try alternative selectors
            product_links = response.css('a[href*="/product/"]::attr(href)').getall()
        
        self.logger.info(f"📄 Found {len(product_links)} products on {response.url}")
        
        for url in product_links[:10]:  # Limit to 10 products for testing
            full_url = response.urljoin(url)
            canonical_url = self.normalize_url(full_url)
            
            # Check robots.txt for product page
            if self.robot_parser.is_allowed("*", canonical_url):
                yield scrapy.Request(
                    canonical_url,
                    callback=self.parse_product,
                    dont_filter=True
                )
            else:
                self.logger.warning(f"🚫 Product blocked by robots.txt: {canonical_url}")
    
    def parse_product(self, response):
        """Extract product data from product page"""
        self.total_count += 1
        
        try:
            # Try to find JSON-LD structured data
            json_ld_scripts = response.css('script[type="application/ld+json"]::text').getall()
            
            product_data = None
            for script in json_ld_scripts:
                try:
                    data = json.loads(script)
                    # Check if it's product data
                    if isinstance(data, dict) and data.get('@type') in ['Product', 'ProductModel']:
                        product_data = data
                        break
                    elif isinstance(data, list):
                        # Sometimes it's an array
                        for item in data:
                            if isinstance(item, dict) and item.get('@type') in ['Product', 'ProductModel']:
                                product_data = item
                                break
                except json.JSONDecodeError:
                    continue
            
            if not product_data:
                # Fallback: scrape from HTML
                product_data = {
                    "name": response.css('h1.product-detail-info__header-name::text').get(),
                    "price": response.css('.price__amount::text').get(),
                    "image": response.css('.product-detail-images__image img::attr(src)').get(),
                    "url": response.url,
                    "scraped_method": "html_fallback"
                }
            
            # Validate we got something
            if not product_data.get('name'):
                raise ValueError("Missing product name")

            product_data["gender"] = infer_gender(
                raw_data=product_data,
                normalized_title=product_data.get("name"),
                canonical_url=response.url,
                source="zara",
            )
            
            self.success_count += 1
            
            # Yield data to pipeline
            yield {
                'source': 'zara',
                'canonical_url': self.normalize_url(response.url),
                'raw_data': product_data,
                'scraped_at': datetime.now().isoformat()
            }
            
            self.logger.info(f"✅ Scraped: {product_data.get('name', 'Unknown')[:50]}")
            
        except Exception as e:
            self.error_count += 1
            self.logger.error(f"❌ Error parsing {response.url}: {str(e)}")
            
            # Log error to Sentry
            sentry_sdk.capture_exception(e)
            
            # Check tripwire
            self.check_error_rate()
    
    def normalize_url(self, url: str) -> str:
        """Remove tracking parameters from URL"""
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        
        # Remove tracking params
        tracking_params = ['utm_source', 'utm_medium', 'utm_campaign', 'fbclid', '_ga', 'gclid']
        clean_params = {
            k: v for k, v in params.items() 
            if k not in tracking_params
        }
        
        clean_query = urlencode(clean_params, doseq=True)
        return urlunparse(parsed._replace(query=clean_query))
    
    def check_error_rate(self):
        """Tripwire: Disable spider if error rate > 20%"""
        if self.total_count < 5:
            return  # Need minimum sample size
        
        error_rate = self.error_count / self.total_count
        
        if self.tripwire_enabled and error_rate > self.max_error_rate:
            # Disable spider in database
            try:
                self.supabase.table("scrape_sources")\
                    .update({
                        "enabled": False,
                        "disabled_reason": f"Tripwire: error_rate={error_rate:.3f} > max_error_rate={self.max_error_rate:.3f}"
                    })\
                    .eq("domain", "zara.com")\
                    .execute()
                
                # Alert via Sentry
                sentry_sdk.capture_message(
                    f"🚨 Zara spider AUTO-DISABLED due to high error rate: {error_rate:.1%} (max={self.max_error_rate:.1%})",
                    level="critical"
                )
                
                self.logger.critical(
                    f"🚨 TRIPWIRE ACTIVATED! Error rate: {error_rate:.1%} "
                    f"({self.error_count}/{self.total_count}). Spider disabled in database."
                )
                
                # Stop the spider
                raise scrapy.exceptions.CloseSpider(f"High error rate detected: {error_rate:.1%}")
            
            except Exception as e:
                self.logger.error(f"Failed to disable spider: {str(e)}")
    
    def closed(self, reason):
        """Called when spider closes"""
        self.logger.info(f"""
        ╔════════════════════════════════════════╗
        ║  ZARA SPIDER SUMMARY                   ║
        ╠════════════════════════════════════════╣
        ║  Total Attempts: {self.total_count:>21} ║
        ║  Successful:     {self.success_count:>21} ║
        ║  Errors:         {self.error_count:>21} ║
        ║  Error Rate:     {(self.error_count/max(self.total_count,1)*100):>20.1f}% ║
        ║  Reason:         {reason[:20]:>21} ║
        ╚════════════════════════════════════════╝
        """)
        
        # Update last_scrape_at in database
        try:
            self.supabase.table("scrape_sources")\
                .update({"last_scrape_at": datetime.now().isoformat()})\
                .eq("domain", "zara.com")\
                .execute()
        except Exception as e:
            self.logger.error(f"Failed to update last_scrape_at: {str(e)}")

# Scrapy settings
custom_settings = {
    'DOWNLOAD_DELAY': 1 / 1.5,  # 1.5 req/sec from config
    'CONCURRENT_REQUESTS': 1,
    'CONCURRENT_REQUESTS_PER_DOMAIN': 1,
    'USER_AGENT': 'Mozilla/5.0 (compatible; AIStylistBot/1.0; +https://ai-stylist.app/bot)',
    'ROBOTSTXT_OBEY': True,
    'ITEM_PIPELINES': {
        'worker.scrapers.pipelines.SupabasePipeline': 300,
    },
}
