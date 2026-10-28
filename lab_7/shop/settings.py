import os

BOT_NAME = "product_lab"
SPIDER_MODULES = ["shop.spiders"]
NEWSPIDER_MODULE = "shop.spiders"
ROBOTSTXT_OBEY = True
USER_AGENT = "ProductLab/1.0 (educational Scrapy project)"
CONCURRENT_REQUESTS = 4
CONCURRENT_REQUESTS_PER_DOMAIN = 2
DOWNLOAD_DELAY = 1.5
DOWNLOAD_TIMEOUT = 60
RETRY_TIMES = 2
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_TARGET_CONCURRENCY = 1
LOG_LEVEL = "INFO"
FEED_EXPORT_ENCODING = "utf-8"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
DOWNLOAD_HANDLERS = {
    "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
}
PLAYWRIGHT_BROWSER_TYPE = "chromium"
PLAYWRIGHT_LAUNCH_OPTIONS = {"headless": True, "args": ["--disable-dev-shm-usage"]}
PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT = 60000
PLAYWRIGHT_MAX_PAGES_PER_CONTEXT = 2
ITEM_PIPELINES = {
    "shop.pipelines.ValidatePipeline": 100,
    "shop.pipelines.ProductImagesPipeline": 200,
    "shop.pipelines.MongoPipeline": 300,
}
IMAGES_STORE = os.getenv("IMAGES_STORE", "data/images")
IMAGES_EXPIRES = 30
IMAGES_MIN_HEIGHT = 1
IMAGES_MIN_WIDTH = 1
MONGO_URI = os.getenv("MONGO_URI", "mongodb://mongodb:27017/")
MONGO_DATABASE = os.getenv("MONGO_DATABASE", "leroy_products")
