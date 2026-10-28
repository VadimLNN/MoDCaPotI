import os
from pprint import pprint
from pymongo import MongoClient

with MongoClient(os.getenv('MONGO_URI', 'mongodb://mongodb:27017/'), serverSelectionTimeoutMS=10000) as client:
    collection = client[os.getenv('MONGO_DATABASE', 'leroy_products')]['products']
    print('Всего товаров:', collection.count_documents({}))
    print('Товаров с числовой ценой:', collection.count_documents({'price': {'$type': 'number'}}))
    for item in collection.find({}, {'_id': 0}).limit(3):
        pprint(item, sort_dicts=False)
