#!/usr/bin/env python3
"""
Run Zara scraper
Usage: python run_scraper.py
"""

from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings
from zara_spider import ZaraSpider
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

def run_zara_scraper():
    """Run the Zara scraper"""
    print("🕷️  Starting Zara scraper...")
    
    # Custom settings
    settings = {
        'ROBOTSTXT_OBEY': True,
        'CONCURRENT_REQUESTS': 1,
        'DOWNLOAD_DELAY': 0.67,  # 1.5 req/sec
        'USER_AGENT': 'Mozilla/5.0 (compatible; AIStylistBot/1.0; +https://ai-stylist.app/bot)',
        'ITEM_PIPELINES': {
            'worker.scrapers.pipelines.SupabasePipeline': 300,
        },
        'LOG_LEVEL': 'INFO',
    }
    
    process = CrawlerProcess(settings)
    process.crawl(ZaraSpider)
    process.start()
    
    print("✅ Scraper finished!")

if __name__ == "__main__":
    run_zara_scraper()
