from datetime import datetime, timezone
import hashlib
import re
from urllib.parse import urljoin

import requests
from lxml import html
from pymongo import MongoClient, ASCENDING, UpdateOne
from pymongo.errors import BulkWriteError


# ============================================================
# НАСТРОЙКИ
# ============================================================

MONGO_URI = "mongodb://mongodb:27017/"
DB_NAME = "news_db"
COLLECTION_NAME = "news"
MAX_PER_SOURCE = 20
TIMEOUT = 15

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})


# ============================================================
# ОБЩИЕ УТИЛИТЫ
# ============================================================

def make_id(url: str) -> str:
    """Детерминированный ID по URL — защита от дублей."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()


def _decode(r: requests.Response) -> str:
    """Декодирует тело ответа, обходя кривой charset от requests."""
    enc = (r.encoding or "").lower()
    # requests для text/html без charset ставит ISO-8859-1 → кракозябры
    if not enc or enc in ("iso-8859-1", "latin-1"):
        m = re.search(rb'charset=["\']?\s*([\w\-]+)', r.content[:2048], re.I)
        enc = m.group(1).decode("ascii").lower() if m else "utf-8"
    # Lenta заявляет utf-8, но бывает и windows-1251
    if enc in ("windows-1251", "cp1251"):
        try:
            return r.content.decode("utf-8")
        except UnicodeDecodeError:
            return r.content.decode("cp1251", errors="replace")
    return r.content.decode(enc, errors="replace")


def fetch(url: str):
    """Скачивает страницу, возвращает lxml-дерево или None."""
    try:
        r = SESSION.get(url, timeout=TIMEOUT)
        r.raise_for_status()
    except Exception as e:
        print(f"[!] Не удалось загрузить {url}: {e}")
        return None
    return html.fromstring(_decode(r))


def extract_date(anchor):
    """Дата из <time>, иначе — из URL вида /news/YYYY/MM/DD/."""
    for node in (anchor, anchor.getparent()):
        if node is None:
            continue
        dt = node.xpath(".//time/@datetime")
        if dt:
            return dt[0]
        # Lenta кладёт в <time> только время вида "19:38" — отбрасываем
        dt = node.xpath(".//time/text()")
        if dt and re.search(r"\d{4}", dt[0]):
            return dt[0].strip()

    m = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", anchor.get("href") or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def normalize_title(text: str) -> str:
    return " ".join(text.split()).strip()


def make_item(source: str, title: str, url: str, anchor, date_str: str) -> dict:
    """Единый формат документа для всех источников."""
    return {
        "source": source,
        "title": title,
        "url": url,
        "published": extract_date(anchor),
        "requested_date": date_str,
        "news_id": make_id(url),
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }


# ============================================================
# ПАРСЕРЫ
# ============================================================

MAIL_SELECTORS = [
    '//div[contains(@class, "daynews")]//a[starts-with(@href, "https://news.mail.ru/")]',
    '//a[starts-with(@href, "") and .//text()]',
    '//a[contains(@href, "newhttps://news.mail.ru/s.mail.ru/") and .//text()]',
]


def parse_mail_ru(date_str: str) -> list[dict]:
    """news.mail.ru — главная страница."""
    tree = fetch("https://news.mail.ru/")
    if tree is None:
        return []

    # Пробуем селекторы по очереди — вёрстка периодически меняется
    links = next((x for sel in MAIL_SELECTORS if (x := tree.xpath(sel))), [])

    news, seen = [], set()
    for a in links:
        url = urljoin("https://news.mail.ru", a.get("href") or "")
        if not url or url in seen:
            continue
        seen.add(url)

        title = normalize_title(" ".join(a.xpath(".//text()")))
        if len(title) < 10:
            continue

        news.append(make_item("news.mail.ru", title, url, a, date_str))
        if len(news) >= MAX_PER_SOURCE:
            break

    print(f"[news.mail.ru] собрано {len(news)}")
    return news


def parse_lenta(date_str: str) -> list[dict]:
    """lenta.ru — главная страница."""
    tree = fetch("https://lenta.ru/")
    if tree is None:
        return []

    news, seen = [], set()
    for a in tree.xpath('//a[contains(@href, "/news/")]'):
        href = a.get("href")
        if not href:
            continue

        # urljoin + нормализация домена (иногда попадается lenta.news)
        url = urljoin("https://lenta.ru/", href).replace(
            "https://lenta.news/", "https://lenta.ru/"
        )
        if url in seen:
            continue
        seen.add(url)

        # Заголовок — из .title / h3 / h2, чтобы не приклеивалось <time>
        nodes = a.xpath(
            './/*[contains(@class, "title")]//text()'
            ' | .//h3//text()'
            ' | .//h2//text()'
        )
        title = normalize_title(" ".join(nodes)) if nodes else ""
        if not title:
            # Фолбэк: весь текст, но без хвостового "19:38"
            raw = normalize_title(" ".join(a.xpath(".//text()")))
            title = re.sub(r"\s+\d{1,2}:\d{2}\s*$", "", raw).strip()

        if len(title) < 10:
            continue

        news.append(make_item("lenta.ru", title, url, a, date_str))
        if len(news) >= MAX_PER_SOURCE:
            break

    print(f"[lenta.ru] собрано {len(news)}")
    return news


# ============================================================
# РАБОТА С MONGODB
# ============================================================

def get_collection():
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    collection = client[DB_NAME][COLLECTION_NAME]
    # Уникальный индекс — гарантия отсутствия дублей
    collection.create_index("news_id", unique=True)
    collection.create_index([("source", ASCENDING)])
    collection.create_index([("published", ASCENDING)])
    return client, collection


def save_news(collection, news: list[dict]) -> dict:
    """Bulk upsert: вставляем только новые (по news_id)."""
    if not news:
        return {"inserted": 0, "matched": 0}

    ops = [
        UpdateOne({"news_id": n["news_id"]}, {"$setOnInsert": n}, upsert=True)
        for n in news
    ]
    try:
        res = collection.bulk_write(ops, ordered=False)
        return {"inserted": res.upserted_count, "matched": res.matched_count}
    except BulkWriteError as e:
        print(f"[!] BulkWriteError: {e.details}")
        return {"inserted": 0, "matched": 0}


def show_from_db(collection, source: str, limit: int = 3):
    cursor = (
        collection
        .find({"source": source}, {"_id": 0, "title": 1, "url": 1, "published": 1})
        .sort("collected_at", -1)
        .limit(limit)
    )
    for item in cursor:
        print(f"  • [{item.get('published') or '—'}] {item['title']}")
        print(f"    {item['url']}")


# ============================================================
# ТОЧКА ВХОДА
# ============================================================

def main():
    raw = input("Введите дату (ДД ММ ГГГГ): ").strip()
    try:
        day, month, year = raw.split()
    except ValueError:
        print("[!] Неверный формат, ожидается ДД ММ ГГГГ")
        return
    date_str = f"{year}-{month}-{day}"

    print(f"\nПарсинг новостей за {date_str}\n")

    all_news = parse_mail_ru(date_str) + parse_lenta(date_str)
    print(f"\n[Итого] собрано {len(all_news)} новостей")

    client, collection = get_collection()
    try:
        stats = save_news(collection, all_news)
        print(f"[MongoDB] вставлено новых: {stats['inserted']}, "
              f"уже было: {stats['matched']}")

        print("\nПоследние новости в БД:")
        print("\nMail.ru:")
        show_from_db(collection, "news.mail.ru")
        print("\nLenta.ru:")
        show_from_db(collection, "lenta.ru")

        print("\nDzen.ru: новости не собраны (SPA — требуется JS-рендеринг)")
    finally:
        client.close()


if __name__ == "__main__":
    main()