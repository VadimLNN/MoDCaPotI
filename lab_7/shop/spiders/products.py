import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import scrapy
from scrapy.exceptions import CloseSpider
from scrapy_playwright.page import PageMethod
from shop.items import ProductLoader, clean_text


def nodes(value):
    """Walk JSON-LD without assuming a fixed nesting depth."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


def json_ld(response):
    result = []
    for text in response.css('script[type="application/ld+json"]::text').getall():
        try:
            result.extend(nodes(json.loads(text)))
        except (ValueError, TypeError):
            continue
    return result


def canonical(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


async def render_page(page):
    # Scroll to trigger lazy loading; this does not bypass CAPTCHA or access checks.
    await page.wait_for_timeout(1000)
    last_height = 0
    for _ in range(12):
        height = await page.evaluate("document.body.scrollHeight")
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await page.wait_for_timeout(500)
        if height == last_height:
            break
        last_height = height


class ProductsSpider(scrapy.Spider):
    name = "products"
    custom_settings = {
        "REQUEST_FINGERPRINTER_CLASS": "shop.pipelines.ProductRequestFingerprinter",
    }

    def __init__(self, category_url, max_products=20, max_pages=3, render=True,
                 gallery_css=None, characteristics_css=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.category_url = category_url
        self.host = urlsplit(category_url).hostname
        if not self.host or urlsplit(category_url).scheme not in ("http", "https"):
            raise ValueError("Specify a full category URL")
        self.allowed_domains = [self.host]
        self.max_products = int(max_products)
        self.max_pages = int(max_pages)
        self.render = str(render).lower() not in ("false", "0", "no")
        self.seen_products = set()
        self.seen_pages = {canonical(category_url) + '?' + urlsplit(category_url).query}
        self.gallery_css = gallery_css or (
            '[data-testid*="gallery"], [data-qa*="gallery"], '
            '[class*="product-gallery"], [class*="ProductGallery"], '
            '[class*="media-gallery"], [class*="MediaGallery"]'
        )
        self.characteristics_css = characteristics_css or (
            '[data-testid*="characteristic"], [data-qa*="characteristic"], '
            '[class*="characteristic"], [class*="Characteristic"], '
            '[itemprop="additionalProperty"]'
        )

    def request(self, url, callback):
        meta = {"handle_httpstatus_all": True}
        if self.render:
            meta.update(playwright=True, playwright_page_methods=[PageMethod(render_page)])
        return scrapy.Request(url, callback=callback, errback=self.failed, meta=meta)

    async def start(self):
        yield self.request(self.category_url, self.parse)

    def diagnose(self, response, reason):
        directory = Path("data/debug")
        directory.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(response.url.encode()).hexdigest()[:16]
        (directory / f"{name}.html").write_text(response.text, encoding="utf-8")
        self.logger.error("%s | %s | HTML: data/debug/%s.html", reason, response.url, name)
        self.crawler.stats.inc_value("products/diagnostic_errors")

    def accessible(self, response):
        if response.status >= 400:
            self.diagnose(response, f"HTTP {response.status}; access denied or server error")
            if response.status in (401, 403, 429):
                raise CloseSpider(f"http_{response.status}")
            return False
        return True

    def failed(self, failure):
        self.crawler.stats.inc_value("products/request_errors")
        self.logger.error("Request failed: %s | %s", failure.request.url, failure.getErrorMessage())

    def parse(self, response):
        if not self.accessible(response):
            return
        links = response.css('a[href*="/product/"]::attr(href)').getall()
        for node in json_ld(response):
            if node.get("@type") in ("Product", "ListItem") and isinstance(node.get("url"), str):
                links.append(node["url"])
        if not links:
            self.diagnose(response, "No product links: check rendered HTML, selectors or access challenge")
            return
        for link in links:
            url = canonical(response.urljoin(link))
            if urlsplit(url).hostname != self.host or "/product/" not in url:
                continue
            if url in self.seen_products:
                continue
            if self.max_products and len(self.seen_products) >= self.max_products:
                break
            self.seen_products.add(url)
            yield self.request(url, self.parse_product)
        if self.max_products and len(self.seen_products) >= self.max_products:
            return
        # Follow only observed pagination links within this same category.
        candidates = response.css('a[rel="next"]::attr(href), a[href*="page="]::attr(href)').getall()
        for link in candidates:
            url = response.urljoin(link)
            parts = urlsplit(url)
            key = canonical(url) + '?' + parts.query
            if parts.hostname != self.host or parts.path.rstrip('/') != urlsplit(self.category_url).path.rstrip('/'):
                continue
            if key in self.seen_pages:
                continue
            if self.max_pages and len(self.seen_pages) >= self.max_pages:
                break
            self.seen_pages.add(key)
            yield self.request(url, self.parse)

    def parse_product(self, response):
        if not self.accessible(response):
            return
        products = [n for n in json_ld(response)
                    if n.get("@type") == "Product" or
                    (isinstance(n.get("@type"), list) and "Product" in n["@type"])]
        # Prefer the current product, not recommendation objects.
        product = next((n for n in products if isinstance(n.get("url"), str)
                        and canonical(response.urljoin(n["url"])) == canonical(response.url)),
                       products[0] if products else {})
        loader = ProductLoader(response=response)
        url = canonical(response.url)
        loader.add_value("url", url)
        loader.add_value("category_url", self.category_url)
        loader.add_value("product_id", str(product.get("sku") or hashlib.sha256(url.encode()).hexdigest()[:20]))
        loader.add_value("name", product.get("name") or response.xpath("string(//h1)").get())
        offers = product.get("offers", {})
        if isinstance(offers, list):
            offers = next((x for x in offers if isinstance(x, dict) and x.get("price") is not None), {})
        if not isinstance(offers, dict):
            offers = {}
        price = offers.get("price")
        if price is None:
            price = response.css('[itemprop="price"]::attr(content), meta[property="product:price:amount"]::attr(content)').get()
        if price is None:
            price = response.xpath('string((//*[@itemprop="price"])[1])').get()
        loader.add_value("price", price)
        loader.add_value("currency", offers.get("priceCurrency") or "RUB")
        images = product.get("image", [])
        if not isinstance(images, list):
            images = [images]
        urls = []
        for image in images:
            if isinstance(image, str):
                urls.append(image)
            elif isinstance(image, dict):
                urls.append(image.get("contentUrl") or image.get("url"))
        gallery = response.css(self.gallery_css)
        # Collect gallery only: unrelated recommendations and logos are excluded.
        urls.extend(gallery.css('img::attr(data-src), img::attr(src)').getall())
        urls.extend(u for u in gallery.css('a::attr(href)').getall()
                    if re.search(r'\.(?:jpe?g|png|webp|avif)(?:\?|$)', u, re.I))
        urls.extend(response.css('[itemprop="image"]::attr(content), [itemprop="image"]::attr(src)').getall())
        for srcset in gallery.css('img::attr(srcset), source::attr(srcset)').getall():
            # Largest available variant, not all resolutions of the same photo.
            candidates = re.split(r",\s*(?=(?:https?:)?//)", srcset)
            if candidates:
                urls.append(candidates[-1].strip().split()[0])
        urls = [response.urljoin(u) for u in urls if isinstance(u, str) and u.strip()]
        urls = [u for u in urls if urlsplit(u).scheme in ("http", "https")
                and not re.search(r"\.(pdf|mp4)(?:\?|$)", u, re.I)]
        loader.add_value("image_urls", urls)
        attributes = product.get("additionalProperty", [])
        if isinstance(attributes, dict):
            attributes = [attributes]
        for entry in attributes:
            if isinstance(entry, dict) and entry.get("name") and entry.get("value") is not None:
                value = entry["value"]
                if entry.get("unitText"):
                    value = f"{value} {entry['unitText']}"
                loader.add_value("characteristics", {entry["name"]: value})
        sections = response.css(self.characteristics_css)
        for section in sections:
            for term in section.css("dt"):
                key = term.xpath("string(.)").get()
                value = term.xpath("string(following-sibling::dd[1])").get()
                if clean_text(key) and clean_text(value):
                    loader.add_value("characteristics", {key: value})
            for row in section.css("tr"):
                cells = row.xpath("./th|./td")
                if len(cells) >= 2:
                    loader.add_value("characteristics", {cells[0].xpath('string(.)').get(): cells[1].xpath('string(.)').get()})
            key = section.css('[itemprop="name"]::attr(content)').get() or section.xpath('string(.//*[@itemprop="name"])').get()
            value = section.css('[itemprop="value"]::attr(content)').get() or section.xpath('string(.//*[@itemprop="value"])').get()
            if key and value:
                loader.add_value("characteristics", {key: value})
        item = loader.load_item()
        if not item.get("name") or item.get("price") is None:
            self.diagnose(response, "Missing name/price; adapt selectors using saved HTML")
        yield item
