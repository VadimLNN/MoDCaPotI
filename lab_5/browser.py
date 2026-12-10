"""Короткоживущий Chromium; профиль только в RAM, без журналов WebDriver."""
import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service

from config import LabError


@contextmanager
def browser(config):
    if not config.headless and not os.getenv('DISPLAY'):
        raise LabError('Для видимого браузера запустите main.py локально в графической сессии с HEADLESS=false (README).')
    ram_dir = Path('/tmp' if os.getenv('IN_DOCKER') == '1' else '/dev/shm')
    if not ram_dir.is_dir() or not os.access(ram_dir, os.W_OK):
        raise LabError('Нужен доступный RAM-каталог /dev/shm для временного профиля Chromium (локальный Linux).')
    executable = os.getenv('CHROMEDRIVER_PATH') or shutil.which('chromedriver')
    binary = os.getenv('CHROMIUM_BINARY') or shutil.which('chromium') or shutil.which('chromium-browser')
    if not executable or not binary:
        raise LabError('Установите совместимые chromium и chromedriver или задайте CHROMIUM_BINARY и CHROMEDRIVER_PATH.')
    driver = None
    with TemporaryDirectory(prefix='lab5-browser-', dir=ram_dir) as profile:
        try:
            options = Options()
            options.binary_location = binary
            options.page_load_strategy = 'eager'
            if config.headless:
                options.add_argument('--headless=new')
            if os.getenv('IN_DOCKER') == '1':
                options.add_argument('--no-sandbox')
            options.add_argument(f'--user-data-dir={profile}')
            options.add_argument('--incognito')
            options.add_argument('--window-size=1440,1000')
            options.add_argument('--disable-logging')
            options.add_argument('--lang=ru-RU')
            options.add_experimental_option('prefs', {
                'credentials_enable_service': False,
                'profile.password_manager_enabled': False,
                'download_restrictions': 3,
            })
            driver = webdriver.Chrome(service=Service(executable, log_output=os.devnull), options=options)
            driver.set_page_load_timeout(config.page_timeout)
            driver.set_script_timeout(config.wait_timeout)
            yield driver
        finally:
            if driver is not None:
                try:
                    driver.quit()
                except WebDriverException:
                    pass
