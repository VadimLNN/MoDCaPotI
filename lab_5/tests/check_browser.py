"""Отдельная Selenium-проверка искусственных DOM, без сети и почтовой авторизации."""
from urllib.parse import quote
from config import Config
from browser import browser
from variant_mail import body_text
from variant_products import parse_card
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
with browser(Config.from_env()) as d:
 d.get('data:text/html;charset=utf-8,'+quote('<div class="letter__body"><p>First<br>Second</p><blockquote style="display:none">Quoted full text</blockquote><script>secret()</script><style>CSS</style><iframe srcdoc="<p>Frame<br>body</p>"></iframe></div>'))
 body = d.find_element(By.CSS_SELECTOR,'.letter__body')
 text = body_text(d,body)
 assert 'First\nSecond' in text and 'Quoted full text' in text and 'secret' not in text and 'CSS' not in text, repr(text)
 d.switch_to.frame(body.find_element(By.TAG_NAME,'iframe'))
 WebDriverWait(d,5).until(lambda d: d.execute_script('return document.readyState')=='complete')
 assert body_text(d,d.find_element(By.TAG_NAME,'body')) == 'Frame\nbody'
 d.switch_to.default_content()
 d.get('data:text/html;charset=utf-8,'+quote('<div class="test-sites-card"><h3 class="card-title"><a href="https://webscraper.io/test-sites/product/test-c999">No price</a></h3></div>'))
 card = parse_card(d.find_element(By.CSS_SELECTOR,'.test-sites-card'))
 assert card['name']=='No price' and card['price'] is None and card['currency'] is None
 print('Selenium synthetic DOM checks: multiline HTML, hidden quote, iframe, card without price: OK')
 print('Browser:', d.capabilities['browserVersion'])
 print('Driver:', d.capabilities['chrome']['chromedriverVersion'].split()[0])
