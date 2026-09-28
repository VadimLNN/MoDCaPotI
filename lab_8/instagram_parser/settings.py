import logging
import os


BOT_NAME = "instagram_parser"

SPIDER_MODULES = ["instagram_parser.spiders"]
NEWSPIDER_MODULE = "instagram_parser.spiders"

USER_AGENT = "Instagram 155.0.0.37.107"

ROBOTSTXT_OBEY = False
DOWNLOAD_DELAY = 1


MONGO_URI = os.getenv(
    "MONGO_URI",
    "mongodb://mongodb:27017/",
)

MONGO_DB = os.getenv(
    "MONGO_DB",
    "instagram_db",
)


ITEM_PIPELINES = {
    "instagram_parser.pipelines.MongoPipeline": 300,
}


# ============================================================
# ЛОГИ
# ============================================================

# Показываем только предупреждения и ошибки Scrapy
LOG_LEVEL = "WARNING"

# Убираем служебную telnet-консоль
TELNETCONSOLE_ENABLED = False

# Убираем DEBUG-логи MongoDB
logging.getLogger("pymongo").setLevel(logging.WARNING)
logging.getLogger("scrapy").setLevel(logging.WARNING)