"""Соединение с MongoDB и повторяемое сохранение обеих коллекций."""
from contextlib import contextmanager
from dataclasses import dataclass

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from config import LabError


@dataclass
class Stats:
    collected: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0

    def show(self):
        print(f"Собрано: {self.collected}; добавлено: {self.inserted}; "
              f"обновлено: {self.updated}; пропущено из-за ошибок: {self.skipped}.")


@contextmanager
def database(config):
    client = None
    try:
        client = MongoClient(config.mongo_uri, serverSelectionTimeoutMS=5000,
                             connectTimeoutMS=5000, socketTimeoutMS=5000,
                             timeoutMS=5000, tz_aware=True)
        client.admin.command('ping')
        db = client[config.mongo_db]
        db.emails.create_index([('mailbox', 1), ('message_id', 1)], unique=True)
        db.products.create_index([('site', 1), ('product_key', 1)], unique=True)
        print('Соединение с MongoDB установлено.')
        yield db
    except PyMongoError:
        raise LabError('Ошибка MongoDB: запустите сервис mongodb, проверьте MONGO_URI и уникальные индексы.') from None
    finally:
        if client is not None:
            client.close()


def save_document(collection, document, keys, stats):
    stats.collected += 1
    try:
        result = collection.update_one({key: document[key] for key in keys},
                                       {'$set': document}, upsert=True)
        if result.upserted_id is not None:
            stats.inserted += 1
        else:
            stats.updated += 1
        return True
    except PyMongoError:
        stats.skipped += 1
        print('Запись собрана, но не сохранена: ошибка MongoDB.')
        return False
