import argparse
from pathlib import Path

from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings
from shop.spiders.products import ProductsSpider

DEFAULT_URL = "https://lemanapro.ru/catalogue/kraski-dlya-sten-i-potolkov/"


def nonnegative(text):
    number = int(text)
    if number < 0:
        raise ValueError("Введите неотрицательное число")
    return number


def main():
    parser = argparse.ArgumentParser(description="Scrapy: товары, фото и MongoDB")
    parser.add_argument("--url")
    parser.add_argument("--limit", type=nonnegative)
    parser.add_argument("--pages", type=nonnegative, default=3)
    parser.add_argument("--no-render", action="store_true")
    args = parser.parse_args()
    url = args.url or input(f"Ссылка на категорию [Enter: краски]: ").strip() or DEFAULT_URL
    limit = args.limit
    while limit is None:
        try:
            limit = nonnegative(input("Максимум товаров [Enter: 20; 0: без ограничения]: ").strip() or "20")
        except ValueError:
            print("Введите целое число от 0.")
    Path("data").mkdir(exist_ok=True)
    settings = get_project_settings()
    settings.set("FEEDS", {"data/products.json": {"format": "json", "overwrite": True, "indent": 2}})
    process = CrawlerProcess(settings)
    crawler = process.create_crawler(ProductsSpider)
    startup_errors = []
    deferred = process.crawl(crawler, category_url=url, max_products=limit,
                            max_pages=args.pages, render=not args.no_render)
    deferred.addErrback(lambda failure: startup_errors.append(failure.getErrorMessage()))
    process.start()
    stats = crawler.stats.get_stats()
    saved = stats.get("products/saved", 0)
    print(f"\nСохранено товаров в MongoDB: {saved}")
    print("Фото: data/images; JSON текущего запуска: data/products.json")
    errors = sum(stats.get(k, 0) for k in (
        "products/request_errors", "products/diagnostic_errors", "products/invalid", "products/incomplete_images", "log_count/ERROR"))
    if startup_errors or errors or not saved:
        print("Запуск неполный или завершился ошибкой. Проверьте журнал и data/debug.")
        for error in startup_errors:
            print(error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
