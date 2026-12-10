from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

from bookparser.spiders.book24 import Book24Spider


if __name__ == "__main__":
    process = CrawlerProcess(get_project_settings())
    crawler = process.create_crawler(Book24Spider)
    process.crawl(crawler)
    process.start()
    count = crawler.stats.get_value("item_scraped_count", 0)
    print(f"Сохранено книг: {count}")
    if not count or crawler.stats.get_value("log_count/ERROR", 0):
        raise SystemExit("Сбор завершился с ошибками — подробности в логах выше.")
