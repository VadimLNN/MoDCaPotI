from pymongo import MongoClient


class BookPipeline:
    @classmethod
    def from_crawler(cls, crawler):
        pipeline = cls()
        pipeline.crawler = crawler
        return pipeline

    def open_spider(self):
        self.client = MongoClient("mongodb://mongodb:27017/", serverSelectionTimeoutMS=5000)
        self.collection = self.client.books_db[self.crawler.spider.name]
        self.collection.create_index("url", unique=True)

    def process_item(self, item):
        self.collection.update_one({"url": item["url"]}, {"$set": dict(item)}, upsert=True)
        return item

    def close_spider(self):
        self.client.close()
