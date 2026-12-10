import unittest
from unittest.mock import Mock

from scrapy.http import HtmlResponse

from bookparser.pipelines import BookPipeline
from bookparser.spiders.book24 import Book24Spider, number


class Book24Tests(unittest.TestCase):
    def parse_book(self, prices="", rating=""):
        html = f'''
            <span itemprop="author"><meta itemprop="name" content="Автор 1"></span>
            <span itemprop="author"><meta itemprop="name" content="Автор 2"></span>
            {rating}
            <div class="product-detail-page__sidebar-holder" data-b24-name="Книга">
                {prices}
            </div>
            <article><meta itemprop="price" content="9999"></article>
        '''
        response = HtmlResponse("https://book24.ru/product/book-1/", body=html, encoding="utf-8")
        return dict(next(Book24Spider().parse_book(response)))

    def test_discount_and_authors(self):
        item = self.parse_book(
            '<span class="product-sidebar-price__price-old">1\u00a0619 ₽</span>'
            '<meta itemprop="price" content="1349">',
            '<meta itemprop="ratingValue" content="4,6">',
        )
        self.assertEqual(item, {
            "url": "https://book24.ru/product/book-1/", "name": "Книга",
            "authors": ["Автор 1", "Автор 2"],
            "price": 1619, "discount_price": 1349, "rating": 4.6,
        })

    def test_no_discount_or_rating(self):
        item = self.parse_book('<meta itemprop="price" content="500">')
        self.assertEqual(item["price"], 500)
        self.assertIsNone(item["discount_price"])
        self.assertIsNone(item["rating"])

    def test_unavailable_price(self):
        self.assertIsNone(self.parse_book()["price"])
        self.assertEqual(number("1\u202f234,50 ₽"), 1234.5)
        with self.assertRaises(ValueError):
            number("не число")

    def test_catalog_only_follows_books(self):
        response = HtmlResponse("https://book24.ru/catalog/fiction-1592/", body='''
            <div class="catalog__product-list">
              <a class="product-card__name" href="/product/book-1/">Книга</a>
            </div>
            <a class="product-card__name" href="/product/advert/">Реклама</a>
        ''', encoding="utf-8")
        requests = list(Book24Spider().parse(response))
        self.assertEqual([r.url for r in requests], ["https://book24.ru/product/book-1/"])

    def test_upsert_by_url(self):
        pipeline = BookPipeline()
        pipeline.collection = Mock()
        item = self.parse_book()
        self.assertIs(pipeline.process_item(item), item)
        pipeline.collection.update_one.assert_called_once_with(
            {"url": item["url"]}, {"$set": item}, upsert=True,
        )


if __name__ == "__main__":
    unittest.main()
