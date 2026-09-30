"""Соединение с MongoDB и повторяемое сохранение обеих коллекций."""
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic, sleep

from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, PyMongoError

from config import LabError
from progress import report as print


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
        client = MongoClient(config.mongo_uri, serverSelectionTimeoutMS=1000,
                             connectTimeoutMS=1000, socketTimeoutMS=5000,
                             timeoutMS=5000, tz_aware=True)
        deadline = monotonic() + config.mongo_timeout
        while True:
            try:
                client.admin.command('ping')
                break
            except ConnectionFailure:
                if monotonic() >= deadline:
                    raise LabError("MongoDB недоступна. Запустите сервис mongodb и проверьте MONGO_URI.") from None
                sleep(min(0.5, max(0, deadline - monotonic())))
        db = client[config.mongo_db]
        # Новая БД lab5 не меняет старую mail_parser и её индексы.
        db.emails.create_index([('mailbox', 1), ('message_id', 1)], unique=True)
        db.products.create_index([('site', 1), ('product_key', 1)], unique=True)
        print('Соединение с MongoDB установлено.')
        yield db
    except PyMongoError:
        raise LabError('Ошибка MongoDB: проверьте доступ, настройки и уникальные индексы. Подробности соединения скрыты.') from None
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
