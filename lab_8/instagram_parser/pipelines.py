from pymongo import MongoClient

from instagram_parser.items import ProfileItem, RelationItem


class MongoPipeline:

    def __init__(self, mongo_uri, mongo_db):
        self.mongo_uri = mongo_uri
        self.mongo_db = mongo_db

    @classmethod
    def from_crawler(cls, crawler):
        return cls(
            mongo_uri=crawler.settings.get("MONGO_URI"),
            mongo_db=crawler.settings.get("MONGO_DB"),
        )

    def open_spider(self):
        self.client = MongoClient(self.mongo_uri)

        self.db = self.client[self.mongo_db]

        self.profiles = self.db["profiles"]
        self.relations = self.db["relations"]

        # Один Instagram-профиль хранится один раз
        self.profiles.create_index(
            "user_id",
            unique=True
        )

        # Одинаковая связь не должна записываться несколько раз
        self.relations.create_index(
            [
                ("owner_id", 1),
                ("related_user_id", 1),
                ("relation", 1),
            ],
            unique=True
        )

    def close_spider(self):
        self.client.close()

    def process_item(self, item):

        if isinstance(item, ProfileItem):

            data = dict(item)

            self.profiles.update_one(
                {
                    "user_id": data["user_id"]
                },
                {
                    "$set": data
                },
                upsert=True
            )

        elif isinstance(item, RelationItem):

            data = dict(item)

            self.relations.update_one(
                {
                    "owner_id": data["owner_id"],
                    "related_user_id": data["related_user_id"],
                    "relation": data["relation"],
                },
                {
                    "$set": data
                },
                upsert=True
            )

        return item