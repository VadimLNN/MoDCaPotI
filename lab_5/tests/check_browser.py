"""Проверка искусственных HTML-страниц в Chromium, без сети и почтового ящика."""
from urllib.parse import quote

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from browser import browser
from config import Config
from variant_mail import body_text
from variant_products import parse_card


def main():
    with browser(Config()) as driver:
        html = '''
            <div class="letter__body">
                <p>First<br>Second</p>
                <blockquote style="display:none">Quoted full text</blockquote>
                <script>secret()</script><style>CSS</style>
                <iframe srcdoc="<p>Frame<br>body</p>"></iframe>
            </div>
        '''
        driver.get('data:text/html;charset=utf-8,' + quote(html))
        body = driver.find_element(By.CSS_SELECTOR, '.letter__body')
        text = body_text(driver, body)
        assert 'First\nSecond' in text and 'Quoted full text' in text, repr(text)
        assert 'secret' not in text and 'CSS' not in text, repr(text)

        driver.switch_to.frame(body.find_element(By.TAG_NAME, 'iframe'))
        WebDriverWait(driver, 5).until(
            lambda d: d.execute_script('return document.readyState') == 'complete')
        assert body_text(driver, driver.find_element(By.TAG_NAME, 'body')) == 'Frame\nbody'
        driver.switch_to.default_content()

        html = '''
            <div class="test-sites-card">
                <h3 class="card-title">
                    <a href="https://webscraper.io/test-sites/product/test-c999">No price</a>
                </h3>
            </div>
        '''
        driver.get('data:text/html;charset=utf-8,' + quote(html))
        card = parse_card(driver.find_element(By.CSS_SELECTOR, '.test-sites-card'))
        assert card['name'] == 'No price' and card['price'] is None and card['currency'] is None
        print('HTML-письмо, скрытая цитата, iframe, товар без цены: OK')
        print('Chromium:', driver.capabilities['browserVersion'])


if __name__ == '__main__':
    main()
