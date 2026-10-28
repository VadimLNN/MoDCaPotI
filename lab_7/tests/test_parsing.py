import json
import unittest
from scrapy.http import HtmlResponse, Request
from shop.items import ProductLoader, parse_price
from shop.spiders.products import ProductsSpider
from shop.pipelines import ProductRequestFingerprinter, ProductImagesPipeline


class ParsingTests(unittest.TestCase):
    def test_prices(self):
        for raw, expected in [('1\u00a0234,50 ₽',1234.5), ('599',599.0), ('12.99',12.99), ('0',0.0)]:
            self.assertEqual(parse_price(raw), expected)
        for raw in ['Цена по запросу', '999 ₽ 1299 ₽', None, '-5', 'NaN']:
            self.assertIsNone(parse_price(raw))

    def test_loader_attributes(self):
        loader = ProductLoader()
        loader.add_value('name', ' Краска &amp; <b>лак</b> ')
        loader.add_value('price', '1 999,90 ₽')
        loader.add_value('characteristics', {' Цвет ': ['Белый', 'Белый', 'Серый'], 'Вес': ' 2 кг '})
        loader.add_value('characteristics', {'Цвет': 'Красный'})
        item = loader.load_item()
        self.assertEqual(item['name'], 'Краска & лак')
        self.assertEqual(item['price'], 1999.9)
        self.assertEqual(item['characteristics'], {'Цвет': ['Белый','Серый','Красный'], 'Вес':'2 кг'})

    def test_product_jsonld_and_gallery(self):
        product = {'@type':'Product', 'name':' Краска ', 'sku':'123',
                   'offers': {'price':'1 234,50', 'priceCurrency':'RUB'},
                   'image':['https://cdn.example/a.jpg'],
                   'additionalProperty':[{'name':'Вес','value':'2','unitText':'кг'}]}
        html = '<script type="application/ld+json">'+json.dumps({'@graph':[product]})+'</script>'
        html += '<div class="product-gallery"><img src="https://cdn.example/b.jpg"></div>'
        html += '<div class="characteristics"><dl><dt>Цвет</dt><dd>Белый</dd></dl></div>'
        html += '<div class="recommendations"><img src="https://cdn.example/unrelated.jpg"></div>'
        response = HtmlResponse(url='https://lemanapro.ru/product/test-123/', body=html.encode(), encoding='utf-8')
        spider = ProductsSpider(category_url='https://lemanapro.ru/catalogue/kraski/', render=False)
        item = list(spider.parse_product(response))[0]
        self.assertEqual(item['price'], 1234.5)
        self.assertEqual(len(item['image_urls']), 2)
        self.assertEqual(item['characteristics'], {'Вес':'2 кг','Цвет':'Белый'})

    def test_same_image_separate_products(self):
        a = Request('https://cdn.example/a.jpg', meta={'product_folder':'product_a'})
        b = Request(a.url, meta={'product_folder':'product_b'})
        self.assertNotEqual(ProductRequestFingerprinter().fingerprint(a), ProductRequestFingerprinter().fingerprint(b))
        pipeline = object.__new__(ProductImagesPipeline)
        self.assertNotEqual(pipeline.file_path(a), pipeline.file_path(b))

    def test_category_limits(self):
        html = '<a href="/product/a/">A</a><a href="/product/a/">A</a><a href="/product/b/">B</a>'
        response = HtmlResponse(url='https://lemanapro.ru/catalogue/kraski/',body=html.encode(),encoding='utf-8')
        spider = ProductsSpider(category_url=response.url, max_products=1, render=False)
        requests = list(spider.parse(response))
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url, 'https://lemanapro.ru/product/a/')


if __name__ == '__main__':
    unittest.main()
