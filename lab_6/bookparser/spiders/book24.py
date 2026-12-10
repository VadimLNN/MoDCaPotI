import re

import scrapy
from scrapy.exceptions import CloseSpider

from bookparser.items import BookItem


def number(text):
    if not text or not text.strip():
        return None
    return float(re.sub(r"[\s₽]", "", text).replace(",", "."))


class Book24Spider(scrapy.Spider):
    name = "book24"
    allowed_domains = ["book24.ru"]
    start_urls = ["https://book24.ru/catalog/khudozhestvennaya-literatura-1592/"]

    def parse(self, response):
        links = response.css(".catalog__product-list .product-card__name::attr(href)").getall()
        if not links:
            raise CloseSpider("Карточки не найдены: проверьте доступ к сайту и разметку.")
        # shortcut: одна страница каталога; добавить пагинацию, если нужен полный каталог.
        yield from response.follow_all(links, callback=self.parse_book)

    def parse_book(self, response):
        sidebar = response.css(".product-detail-page__sidebar-holder")
        name = sidebar.attrib.get("data-b24-name", "").strip()
        if not name:
            raise ValueError(f"Не найдена книга: {response.url}")
        price = number(sidebar.css('[itemprop="price"]::attr(content)').get())
        old_price = number(sidebar.css(".product-sidebar-price__price-old::text").get())
        yield BookItem(
            url=response.url,
            name=name,
            authors=response.css('[itemprop="author"] [itemprop="name"]::attr(content)').getall(),
            price=old_price if old_price is not None else price,
            discount_price=price if old_price is not None else None,
            rating=number(response.css('[itemprop="ratingValue"]::attr(content)').get()),
        )
