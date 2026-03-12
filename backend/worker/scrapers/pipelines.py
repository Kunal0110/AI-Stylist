from supabase import create_client
from datetime import datetime
import os
import uuid
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from dotenv import load_dotenv

load_dotenv()

class SupabasePipeline:
    """Pipeline to insert scraped data into Supabase"""
    
    def __init__(self):
        self.supabase = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_KEY")
        )
        self.insert_count = 0
        self.duplicate_count = 0
        self.error_count = 0
        self.pipeline_version = os.getenv("SCRAPER_PIPELINE_VERSION", "sprint13")
        self.ingest_run_id = None

    def _canonicalize_url(self, url: str) -> str:
        if not url:
            return url
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        tracking = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "_ga"}
        clean = {k: v for k, v in params.items() if k not in tracking}
        return urlunparse(parsed._replace(query=urlencode(clean, doseq=True)))
    
    def process_item(self, item, spider):
        """Process each scraped item"""
        try:
            # Insert into product_sources
            result = self.supabase.table("product_sources").insert({
                "source": item["source"],
                "canonical_url": self._canonicalize_url(item["canonical_url"]),
                "raw_data": item["raw_data"],
                "image_urls": item.get("image_urls"),
                "scraped_at": item["scraped_at"],
                "pipeline_version": self.pipeline_version,
            }).execute()
            
            if result.data:
                product_source_id = result.data[0]["id"]
                
                # Log provenance
                self.supabase.table("fact_provenance").insert({
                    "product_id": None,
                    "fact_type": "raw_product_data",
                    "source": f"{item['source']}_scraper",
                    "source_url": item["canonical_url"],
                    "confidence": 1.0,
                    "model_version": "scraper-v1.0",
                    "pipeline_version": self.pipeline_version,
                    "computed_at": item["scraped_at"],
                    "metadata": {"product_source_id": product_source_id},
                }).execute()
                
                self.insert_count += 1
                spider.logger.info(f"💾 Inserted into DB: {item['canonical_url'][:60]}...")
            
        except Exception as e:
            error_msg = str(e).lower()
            
            # Check if it's a duplicate key error
            if "duplicate key" in error_msg or "unique constraint" in error_msg:
                self.duplicate_count += 1
                spider.logger.debug(f"⏭️  Duplicate (skipped): {item['canonical_url'][:60]}...")
            else:
                self.error_count += 1
                spider.logger.error(f"❌ DB Error: {str(e)}")
        
        return item

    def open_spider(self, spider):
        domain = getattr(spider, "store_domain", None) or getattr(spider, "name", None)
        self.ingest_run_id = str(uuid.uuid4())
        try:
            self.supabase.table("catalog_ingest_runs").insert({
                "id": self.ingest_run_id,
                "source_kind": "scrape",
                "source_name": str(domain or "unknown"),
                "status": "running",
                "items_seen": 0,
                "items_inserted": 0,
                "items_updated": 0,
                "items_skipped": 0,
                "items_errored": 0,
                "metadata": {"pipeline_version": self.pipeline_version},
                "started_at": datetime.now().isoformat(),
            }).execute()
        except Exception:
            self.ingest_run_id = None
    
    def close_spider(self, spider):
        """Called when spider closes"""
        domain = getattr(spider, "store_domain", None) or getattr(spider, "name", None)
        total = self.insert_count + self.duplicate_count + self.error_count
        error_rate = (self.error_count / max(total, 1))
        try:
            cfg = (
                self.supabase.table("scrape_sources")
                .select("id,tripwire_enabled,max_error_rate,consecutive_error_limit,enabled")
                .eq("domain", domain if "." in str(domain) else f"{domain}.com")
                .limit(1)
                .execute()
            )
            row = (cfg.data or [None])[0]
            if row:
                should_disable = bool(row.get("tripwire_enabled")) and error_rate > float(row.get("max_error_rate") or 0.2)
                update_payload = {
                    "last_scrape_at": datetime.now().isoformat(),
                    "disabled_reason": (
                        f"Tripwire: error_rate={error_rate:.3f} exceeds max_error_rate={row.get('max_error_rate')}"
                        if should_disable else None
                    ),
                    "enabled": False if should_disable else row.get("enabled", True),
                }
                self.supabase.table("scrape_sources").update(update_payload).eq("id", row["id"]).execute()
        except Exception:
            pass

        spider.logger.info(f"""
        ╔════════════════════════════════════════╗
        ║  PIPELINE SUMMARY                      ║
        ╠════════════════════════════════════════╣
        ║  Inserted:       {self.insert_count:>21} ║
        ║  Duplicates:     {self.duplicate_count:>21} ║
        ║  Errors:         {self.error_count:>21} ║
        ║  Error Rate:     {(error_rate*100):>20.1f}% ║
        ╚════════════════════════════════════════╝
        """)
        try:
            if self.ingest_run_id:
                self.supabase.table("catalog_ingest_runs").update({
                    "status": "completed" if self.error_count == 0 else "completed",
                    "items_seen": total,
                    "items_inserted": self.insert_count,
                    "items_updated": 0,
                    "items_skipped": self.duplicate_count,
                    "items_errored": self.error_count,
                    "completed_at": datetime.now().isoformat(),
                    "metadata": {
                        "pipeline_version": self.pipeline_version,
                        "error_rate": error_rate,
                        "domain": domain,
                    },
                }).eq("id", self.ingest_run_id).execute()
        except Exception:
            pass
