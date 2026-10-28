import html
import re
from decimal import Decimal, InvalidOperation

import scrapy
from scrapy.loader import ItemLoader
from itemloaders.processors import MapCompose, TakeFirst, Identity
from w3lib.html import remove_tags


def clean_text(value):
    return " ".join(html.unescape(remove_tags(str(value))).split()).strip()


def parse_price(value):
    # Do not turn a missing price into zero or join two different prices.
    text = clean_text(value)
    match = re.fullmatch(r"(?:от\s*)?([0-9][0-9\s]*(?:[.,][0-9]{1,2})?)\s*(?:₽|руб\.?|RUB)?", text, re.I)
    if not match:
        return None
    try:
        number = Decimal(re.sub(r"\s+", "", match[1]).replace(",", "."))
        return float(number)
    except InvalidOperation:
        return None


def normalize_attributes(values):
    # Arbitrary names and counts; repeated names retain all distinct values.
    result = {}
    for value in values:
        if not isinstance(value, dict):
            continue
        for key, raw in value.items():
            key = clean_text(key)
            if not key:
                continue
            raw_values = raw if isinstance(raw, list) else [raw]
            target = result.setdefault(key, [])
            for part in raw_values:
                if part is not None:
                    text = clean_text(part)
                    if text and text not in target:
                        target.append(text)
    return {k: v[0] if len(v) == 1 else v for k, v in result.items() if v}


class Product(scrapy.Item):
    product_id = scrapy.Field()
    name = scrapy.Field()
    url = scrapy.Field()
    category_url = scrapy.Field()
    price = scrapy.Field()
    currency = scrapy.Field()
    image_urls = scrapy.Field()
    images = scrapy.Field()
    image_errors = scrapy.Field()
    image_count_requested = scrapy.Field()
    image_count_downloaded = scrapy.Field()
    characteristics = scrapy.Field()
    folder = scrapy.Field()
    scraped_at = scrapy.Field()


class ProductLoader(ItemLoader):
    default_item_class = Product
    default_output_processor = TakeFirst()
    name_in = MapCompose(clean_text)
    price_in = MapCompose(parse_price)
    image_urls_in = MapCompose(clean_text)
    image_urls_out = lambda self, values: list(dict.fromkeys(values))
    characteristics_in = Identity()
    characteristics_out = staticmethod(normalize_attributes)
