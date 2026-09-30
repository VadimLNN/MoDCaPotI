"""Вариант II: реальный Selenium-сбор каталога с кнопкой Load More."""
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from time import monotonic
from urllib.parse import urlsplit, urlunsplit

from bson.decimal128 import Decimal128
from selenium.common.exceptions import (NoSuchElementException, StaleElementReferenceException,
                                        TimeoutException, WebDriverException)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from browser import browser, diagnose
from config import LabError
from progress import report as print
from storage import Stats, database, save_document

SITE = 'webscraper.io'
SECTION = 'Учебный каталог автомобилей — Load More'
PRODUCTS_URL = 'https://webscraper.io/test-sites/load-more'
CARD = '.test-items-container .test-sites-card'
MORE = '.load-more-btn'


def parse_price(value):
    """Десятичное число без потери точности; неизвестная цена -> None."""
    if not value:
        return None
    text = re.sub(r'(USD|EUR|RUB|руб\.?|[$€₽])', '', value, flags=re.I)
    text = re.sub(r'[\s\u00a0\u202f]', '', text)
    if not re.fullmatch(r'\d[\d.,]*', text):
        return None
    if ',' in text and '.' in text:
        decimal_separator = ',' if text.rfind(',') > text.rfind('.') else '.'
        text = text.replace('.' if decimal_separator == ',' else ',', '')
        text = text.replace(decimal_separator, '.')
    elif ',' in text or '.' in text:
        separator = ',' if ',' in text else '.'
        parts = text.split(separator)
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]):
            text = ''.join(parts)
        elif len(parts) == 2 and len(parts[1]) in (1, 2):
            text = '.'.join(parts)
        else:
            return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def normalize_url(url):
    parts = urlsplit(url)
    if parts.scheme not in {'http', 'https'} or parts.hostname != SITE:
        raise ValueError('URL вне каталога')
    return urlunsplit(('https', SITE, parts.path.rstrip('/'), '', ''))


def parse_card(card):
    link = card.find_element(By.CSS_SELECTOR, '.card-title a')
    url = normalize_url(link.get_attribute('href'))
    title = link.text.strip()
    if not title:
        raise ValueError('Пустое название')
    match = re.search(r'-(c\d+)$', urlsplit(url).path)
    product_id = match.group(1) if match else None
    prices = card.find_elements(By.CSS_SELECTOR, '[itemprop="price"]')
    price = parse_price(prices[0].text) if prices else None
    currencies = card.find_elements(By.CSS_SELECTOR, '[itemprop="priceCurrency"]')
    currency = currencies[0].get_attribute('content') if currencies else None
    return {
        'site': SITE, 'section': SECTION, 'product_id': product_id,
        'product_key': f'id:{product_id}' if product_id else f'url:{url}',
        'name': title, 'price': Decimal128(price) if price is not None else None,
        'old_price': None, 'currency': currency or None, 'url': url,
        # rarity-rating описывает редкость автомобиля, а не оценки покупателей.
        'rating': None, 'review_count': None,
        'collected_at': datetime.now(timezone.utc),
    }


def collect_products(driver, config, limit, collection, stats):
    deadline = monotonic() + config.run_timeout
    driver.get(PRODUCTS_URL)
    try:
        WebDriverWait(driver, config.wait_timeout).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, CARD)))
    except TimeoutException:
        raise LabError('Каталог не показал карточки: возможны блокировка, ошибка сети или изменение страницы. Пустой результат не сохранён как успех.') from None
    seen, failed = set(), set()
    attempts = stalls = 0
    reason = 'достигнут лимит'
    while len(seen) < limit:
        if monotonic() >= deadline:
            reason = 'истекло время сбора; результат частичный'
            break
        for position, card in enumerate(driver.find_elements(By.CSS_SELECTOR, CARD)):
            if len(seen) >= limit or monotonic() >= deadline:
                break
            try:
                product = parse_card(card)
                if product['product_key'] in seen:
                    continue
                seen.add(product['product_key'])
                save_document(collection, product, ('site', 'product_key'), stats)
                price = str(product['price']) if product['price'] is not None else 'цена не указана'
                print(f"{len(seen)}. {product['name']} — {price} {product['currency'] or ''}")
            except (NoSuchElementException, StaleElementReferenceException, ValueError):
                if position not in failed:
                    failed.add(position)
                    stats.skipped += 1
                    print('Карточка пропущена: не удалось прочитать название или URL.')
        if len(seen) >= limit:
            break
        containers = driver.find_elements(By.CSS_SELECTOR, '.test-items-container')
        if containers:
            current = containers[0].get_attribute('data-current-page')
            last = containers[0].get_attribute('data-last-page')
            if current and last and current.isdigit() and last.isdigit() and int(current) >= int(last):
                reason = 'конец каталога'
                break
        buttons = driver.find_elements(By.CSS_SELECTOR, MORE)
        if not buttons or not buttons[0].is_displayed():
            reason = 'кнопка подгрузки отсутствует; конец доступного списка'
            break
        if attempts >= config.load_attempts or stalls >= config.stall_attempts:
            reason = 'лимит попыток подгрузки / нет новых товаров; результат частичный'
            break
        remaining = deadline - monotonic()
        if remaining <= 0:
            reason = 'истекло время сбора; результат частичный'
            break
        attempts += 1
        before = len(driver.find_elements(By.CSS_SELECTOR, CARD))
        try:
            button = WebDriverWait(driver, min(config.wait_timeout, remaining)).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, MORE)))
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", button)
            button.click()
            WebDriverWait(driver, max(0.1, min(config.wait_timeout, deadline - monotonic()))).until(
                lambda d: len(d.find_elements(By.CSS_SELECTOR, CARD)) > before)
            # Проверяем новые ключи, а не только рост количества DOM-узлов.
            keys = set()
            for card in driver.find_elements(By.CSS_SELECTOR, CARD):
                try:
                    keys.add(parse_card(card)['product_key'])
                except (NoSuchElementException, StaleElementReferenceException, ValueError):
                    pass
            stalls = 0 if keys - seen else stalls + 1
            print(f'Подгрузка {attempts}: карточек в браузере — {len(driver.find_elements(By.CSS_SELECTOR, CARD))}.')
        except TimeoutException:
            stalls += 1
            print(f'Подгрузка не дала новых карточек (попытка {stalls}/{config.stall_attempts}).')
    print(f'Сбор завершён: {reason}.')
    if not seen:
        raise LabError('Ни одной корректной карточки собрать не удалось.')


def run(config, limit):
    stats = Stats()
    try:
        with database(config) as db, browser(config) as driver:
            print('Открываем динамический каталог через Selenium…')
            try:
                collect_products(driver, config, limit, db.products, stats)
            except (LabError, WebDriverException):
                diagnose(driver, config, 'products')
                raise
    finally:
        stats.show()
