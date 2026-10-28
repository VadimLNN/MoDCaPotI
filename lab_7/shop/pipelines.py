import hashlib
from datetime import datetime, timezone
from pathlib import Path

import scrapy
from scrapy.exceptions import DropItem
from scrapy.pipelines.images import ImagesPipeline
from scrapy.utils.request import fingerprint
from pymongo import MongoClient


class ProductRequestFingerprinter:
    """Keep identical photos in each product folder, even within one run."""
    def fingerprint(self, request):
        return hashlib.sha256(fingerprint(request) + request.meta.get("product_folder", "").encode()).digest()


class ValidatePipeline:
    def process_item(self, item, spider):
        if not item.get("name") or not item.get("url") or item.get("price") is None:
            spider.crawler.stats.inc_value("products/invalid")
            raise DropItem(f"Missing name, URL or numeric price: {item.get('url')}")
        item.setdefault("image_urls", [])
        item.setdefault("characteristics", {})
        item["folder"] = hashlib.sha256(item["url"].encode()).hexdigest()[:20]
        Path(spider.settings["IMAGES_STORE"], item["folder"]).mkdir(parents=True, exist_ok=True)
        item["scraped_at"] = datetime.now(timezone.utc).isoformat()
        return item


class ProductImagesPipeline(ImagesPipeline):
    def get_media_requests(self, item, info):
        for url in item["image_urls"]:
            yield scrapy.Request(url, headers={"Referer": item["url"]},
                                 meta={"product_folder": item["folder"], "allow_offsite": True})

    def file_path(self, request, response=None, info=None, *, item=None):
        name = hashlib.sha256(request.url.encode()).hexdigest()[:24]
        return f"{request.meta['product_folder']}/{name}.jpg"

    def item_completed(self, results, item, info):
        item["images"] = [result for ok, result in results if ok]
        item["image_errors"] = [
            {"url": url, "error": str(result)}
            for url, (ok, result) in zip(item["image_urls"], results) if not ok
        ]
        item["image_count_requested"] = len(item["image_urls"])
        item["image_count_downloaded"] = len(item["images"])
        if item["image_errors"] or not item["images"]:
            info.spider.crawler.stats.inc_value("products/incomplete_images")
            info.spider.logger.warning("Photos incomplete: %s (%s/%s)", item["url"],
                                       len(item["images"]), len(item["image_urls"]))
        return item


class MongoPipeline:
    @classmethod
    def from_crawler(cls, crawler):
        obj = cls()
        obj.settings = crawler.settings
        return obj

    def open_spider(self, spider):
        self.client = MongoClient(self.settings["MONGO_URI"], serverSelectionTimeoutMS=10000)
        self.client.admin.command("ping")
        self.collection = self.client[self.settings["MONGO_DATABASE"]]["products"]
        self.collection.create_index("url", unique=True)

    def process_item(self, item, spider):
        self.collection.replace_one({"url": item["url"]}, dict(item), upsert=True)
        spider.crawler.stats.inc_value("products/saved")
        spider.logger.info("Saved: %s | %s | photos %s/%s", item["name"], item["price"],
                           item["image_count_downloaded"], item["image_count_requested"])
        return item

    def close_spider(self, spider):
        self.client.close()
