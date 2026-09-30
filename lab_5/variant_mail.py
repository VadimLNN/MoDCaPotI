"""Вариант I: пошаговый вход Mail.ru/VK ID и чтение открытых писем."""
import re
from datetime import datetime, timezone
from time import monotonic
from urllib.parse import urlsplit, urlunsplit

from selenium.common.exceptions import (NoSuchElementException, NoSuchFrameException,
    NoSuchWindowException, StaleElementReferenceException, TimeoutException, WebDriverException)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from browser import browser, diagnose
from config import LabError
from progress import report as print
from storage import Stats, database, save_document

LOGIN_URL = 'https://account.mail.ru/login'
INBOX_URL = 'https://e.mail.ru/inbox/'
AUTH_HOSTS = {'account.mail.ru', 'id.vk.ru', 'id.vk.com', 'e.mail.ru', 'mail.ru'}
# #email проверен на публичной форме VK ID 30.09.2026.
LOGIN_INPUT = 'input#email'
PASSWORD_INPUT = 'input[type="password"]'
INBOX_LINK = 'a[href="/inbox/"], a[href="https://e.mail.ru/inbox/"]'
MESSAGE_LINKS = 'a.llc[href], a[href*="/message/"]'
# Почтовый DOM за авторизацией: эти селекторы требуют проверки на своём ящике.
BODY = '.letter__body'
SENDER = '[email]'
DATE = '.letter__date'
SUBJECT = '.thread__subject'


def visible(driver, selector):
    return next((e for e in driver.find_elements(By.CSS_SELECTOR, selector) if e.is_displayed()), None)


def classify_auth_text(text):
    text = text.lower()
    if any(s in text for s in ('неверный пароль', 'неправильный пароль', 'неверное имя',
                              'аккаунт не найден', 'wrong password', 'incorrect password',
                              "account doesn't exist", 'account not found', 'incorrect login or password')):
        return 'credentials'
    if any(s in text for s in ('captcha', 'капч', 'код из sms', 'код из смс', 'код подтверждения',
                              'подтвердите вход', 'подтвердите, что вы', 'verification code',
                              'confirm your identity', 'two-factor', 'проверка безопасности')):
        return 'challenge'
    if any(s in text for s in ('слишком много попыток', 'too many attempts',
                              'доступ ограничен', 'access denied', 'temporarily blocked')):
        return 'blocked'
    return None


def in_mailbox(driver):
    return (urlsplit(driver.current_url).hostname == 'e.mail.ru'
            and visible(driver, INBOX_LINK) is not None)


def inspect_context(driver, depth=0):
    """Оставляет WebDriver в найденном контексте; не вводит данные в чужие frames."""
    host = driver.execute_script('return location.hostname')
    if host in AUTH_HOSTS:
        if in_mailbox(driver):
            return ('inbox', None)
        body = driver.find_elements(By.TAG_NAME, 'body')
        state = classify_auth_text(body[0].text) if body else None
        if state:
            return (state, None)
        if visible(driver, 'input[autocomplete="one-time-code"]') is not None:
            return ('challenge', None)
        password = visible(driver, PASSWORD_INPUT)
        if password is not None:
            return ('password', password)
        email = visible(driver, LOGIN_INPUT)
        if email is not None:
            return ('email', email)
    if depth < 3:
        for frame in driver.find_elements(By.TAG_NAME, 'iframe'):
            if not frame.is_displayed():
                continue
            src = frame.get_attribute('src') or ''
            if 'captcha' in src.lower():
                return ('challenge', None)
            try:
                driver.switch_to.frame(frame)
                result = inspect_context(driver, depth + 1)
                if result:
                    return result
                driver.switch_to.parent_frame()
            except (NoSuchFrameException, StaleElementReferenceException):
                driver.switch_to.default_content()
                return None
    return None


def auth_state(driver):
    for handle in reversed(driver.window_handles):
        try:
            driver.switch_to.window(handle)
            driver.switch_to.default_content()
            result = inspect_context(driver)
            if result:
                return result
        except (NoSuchWindowException, StaleElementReferenceException):
            continue
    return None


def manual_login(driver, config, reason):
    if config.headless:
        raise LabError(f'{reason} В headless продолжить нельзя. Запустите локально HEADLESS=false и пройдите проверку в видимом браузере (README).')
    print(f'{reason} Завершите вход в открытом браузере. Ожидаем до {config.manual_timeout} с; продолжение автоматическое.')
    try:
        WebDriverWait(driver, config.manual_timeout).until(
            lambda d: (state := auth_state(d)) and state[0] == 'inbox')
    except TimeoutException:
        raise LabError('Время ручного входа истекло. Вход не подтверждён.') from None


def login(driver, config, mailbox, password):
    print('Открываем форму Mail.ru; ожидаем этапы входа VK ID…')
    driver.get(LOGIN_URL)
    submitted_email = submitted_password = False
    deadline = monotonic() + config.run_timeout
    while monotonic() < deadline:
        try:
            state, element = WebDriverWait(driver, min(config.wait_timeout, max(0.1, deadline - monotonic()))).until(
                lambda d: (result if (result := auth_state(d)) and not (
                    result[0] == 'email' and submitted_email or
                    result[0] == 'password' and submitted_password) else False))
        except TimeoutException:
            manual_login(driver, config, 'Ожидаемый этап авторизации не появился: таймаут сети или изменение формы.')
            break
        if state == 'inbox':
            break
        if state == 'credentials':
            raise LabError('Сайт отклонил учётные данные. Проверьте адрес и пароль; автоматических повторов входа нет.')
        if state == 'blocked':
            raise LabError('Сайт ограничил доступ или число попыток входа. Повторите позже.')
        if state == 'challenge':
            manual_login(driver, config, 'Требуется CAPTCHA, код 2FA или ручное подтверждение.')
            break
        if state == 'email':
            element.clear()
            element.send_keys(mailbox)
            remember = visible(driver, 'input[name="save_user"]')
            if remember is not None and remember.is_selected():
                remember.click()
            submitted_email = True
            print('Логин введён; ожидаем пароль или дополнительную проверку…')
        elif state == 'password':
            element.send_keys(password)
            submitted_password = True
            print('Пароль отправляется; ожидаем подтверждение входа…')
        # Submit только внутри формы найденного поля, в текущем frame.
        form = element.find_element(By.XPATH, './ancestor::form')
        button = form.find_element(By.CSS_SELECTOR, 'button[type="submit"]')
        try:
            WebDriverWait(driver, config.wait_timeout).until(EC.element_to_be_clickable(button)).click()
        except TimeoutException:
            manual_login(driver, config,
                         'Кнопка входа недоступна: возможна дополнительная проверка или изменение формы.')
            break
    else:
        raise LabError('Истекло общее время авторизации; вход не подтверждён.')
    driver.switch_to.default_content()
    print('Почтовый интерфейс открыт. Вход подтверждён.')


def message_identity(url):
    parts = urlsplit(url)
    if parts.hostname != 'e.mail.ru' or parts.scheme != 'https':
        return None
    match = re.fullmatch(r'/(?:inbox|message)/([\w:.-]+)/?', parts.path)
    if not match:
        return None
    return match.group(1), urlunsplit(('https', 'e.mail.ru', parts.path.rstrip('/') + '/', '', ''))


def inbox_messages(driver):
    result = {}
    for link in driver.find_elements(By.CSS_SELECTOR, MESSAGE_LINKS):
        try:
            identity = message_identity(link.get_attribute('href') or '')
            if identity:
                result[identity[0]] = identity[1]
        except StaleElementReferenceException:
            continue
    return result


def empty_inbox(driver):
    # Явное сообщение пустой папки, а не отсутствие карточек во время загрузки.
    text = driver.find_element(By.TAG_NAME, 'body').text.lower()
    return not inbox_messages(driver) and any(s in text for s in (
        'в папке «входящие» нет писем', 'в этой папке нет писем',
        'нет писем во входящих', 'здесь пока нет писем', 'писем нет', 'inbox is empty'))


def body_text(driver, element):
    """Текст всего тела, включая скрытую цитату; без скриптов и стилей."""
    return driver.execute_script('''
        const blocks = new Set(['P','DIV','SECTION','ARTICLE','TR','LI','UL','OL',
                                'BLOCKQUOTE','PRE','H1','H2','H3','H4','H5','H6']);
        function read(n) {
            if (n.nodeType === Node.TEXT_NODE) return n.textContent;
            if (n.nodeType !== Node.ELEMENT_NODE) return '';
            if (['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','IFRAME'].includes(n.tagName)) return '';
            if (n.tagName === 'BR') return '\\n';
            const text = [...n.childNodes].map(read).join('');
            return blocks.has(n.tagName) ? '\\n' + text + '\\n' : text;
        }
        return read(arguments[0]).replace(/\\r\\n/g, '\\n')
            .replace(/[ \\t]+\\n/g, '\\n').replace(/\\n{3,}/g, '\\n\\n').trim();
    ''', element)


def read_message(driver, config, mailbox, message_id, url):
    driver.get(url)
    body = WebDriverWait(driver, config.wait_timeout).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, BODY)))
    bodies = driver.find_elements(By.CSS_SELECTOR, BODY)
    if len(bodies) != 1:
        raise LabError('Открылась цепочка с несколькими письмами: однозначно определить тело нельзя. Отключите группировку писем в настройках ящика.')
    letter = body.find_element(By.XPATH,
        './ancestor::*[contains(concat(" ", normalize-space(@class), " "), " letter ")][1]')
    sender = letter.find_element(By.CSS_SELECTOR, SENDER).get_attribute('email')
    date = letter.find_element(By.CSS_SELECTOR, DATE)
    sent_date = date.get_attribute('title') or date.text.strip()
    subject = driver.find_element(By.CSS_SELECTOR, SUBJECT).text.strip()
    if subject.lower() in {'(без темы)', 'без темы', '(no subject)'}:
        subject = ''
    if not sender or not sent_date:
        raise LabError('Не удалось прочитать отправителя или дату письма.')
    text = body_text(driver, body)
    frames = body.find_elements(By.TAG_NAME, 'iframe')
    for frame in frames:
        try:
            driver.switch_to.frame(frame)
            WebDriverWait(driver, config.wait_timeout).until(
                lambda d: d.execute_script('return document.readyState') == 'complete')
            frame_body = driver.find_element(By.TAG_NAME, 'body')
            frame_text = body_text(driver, frame_body)
            text += ('\n' if text and frame_text else '') + frame_text
        finally:
            driver.switch_to.default_content()
    return {'mailbox': mailbox.lower(), 'message_id': message_id, 'url': url,
            'sender': sender, 'sent_date': sent_date, 'subject': subject,
            'body': text.replace('\r\n', '\n'), 'collected_at': datetime.now(timezone.utc)}


def collect_mail(driver, config, mailbox, limit, collection, stats):
    print('Открываем входящие…')
    driver.get(INBOX_URL)
    try:
        WebDriverWait(driver, config.wait_timeout).until(lambda d: inbox_messages(d) or empty_inbox(d))
    except TimeoutException:
        raise LabError('Входящие не загрузились или изменился DOM. Отсутствие найденных ссылок не означает пустой ящик.') from None
    if empty_inbox(driver):
        print('Входящие пусты: сайт показал сообщение об отсутствии писем.')
        return
    list_window = driver.current_window_handle
    seen = set()
    deadline = monotonic() + config.run_timeout
    attempts = stalls = 0
    while stats.collected < limit and monotonic() < deadline:
        messages = inbox_messages(driver)
        for message_id, url in messages.items():
            if message_id in seen:
                continue
            if stats.collected >= limit or monotonic() >= deadline:
                break
            seen.add(message_id)
            try:
                driver.switch_to.new_window('tab')
                document = read_message(driver, config, mailbox, message_id, url)
                save_document(collection, document, ('mailbox', 'message_id'), stats)
                print(f'Прочитано писем: {stats.collected}.')
            except (LabError, NoSuchElementException, TimeoutException, StaleElementReferenceException) as exc:
                stats.skipped += 1
                print(str(exc) if isinstance(exc, LabError) else 'Письмо пропущено: его структура не распознана или загрузка не завершилась.')
                diagnose(driver, config, 'mail')
            finally:
                if driver.current_window_handle != list_window:
                    driver.close()
                driver.switch_to.window(list_window)
        if stats.collected >= limit:
            print('Достигнут лимит писем.')
            break
        if attempts >= config.load_attempts or stalls >= config.stall_attempts:
            print('Остановлено: новые письма не появляются или исчерпан лимит подгрузок. Возможно, достигнут конец списка.')
            break
        links = driver.find_elements(By.CSS_SELECTOR, MESSAGE_LINKS)
        if not links:
            raise LabError('Список входящих исчез во время сбора.')
        attempts += 1
        # Mail.ru использует внутренний прокручиваемый список, а не window.scrollTo.
        driver.execute_script('''
            const last = arguments[0]; last.scrollIntoView({block: 'end'});
            let p = last.parentElement;
            while (p && !(p.scrollHeight > p.clientHeight && /auto|scroll/.test(getComputedStyle(p).overflowY))) p = p.parentElement;
            if (p) p.scrollTop = p.scrollHeight;
        ''', links[-1])
        try:
            WebDriverWait(driver, max(0.1, min(config.wait_timeout, deadline - monotonic()))).until(
                lambda d: bool(set(inbox_messages(d)) - seen))
            stalls = 0
        except TimeoutException:
            stalls += 1
    if monotonic() >= deadline:
        print('Истекло время сбора; сохранены уже прочитанные письма.')
    if stats.collected == 0 and stats.skipped:
        raise LabError('Список писем найден, но ни одно письмо не удалось прочитать полностью.')


def run(config, mailbox, password, limit):
    stats = Stats()
    try:
        with database(config) as db, browser(config) as driver:
            try:
                login(driver, config, mailbox, password)
                password = None
                collect_mail(driver, config, mailbox, limit, db.emails, stats)
            except (LabError, WebDriverException):
                diagnose(driver, config, 'mail')
                raise
    finally:
        password = None
        stats.show()
