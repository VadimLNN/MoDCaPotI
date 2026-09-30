"""Локальная веб-панель: один сбор за раз, пароль вводится прямо на сайте почты."""
import hmac
import os
import secrets
import signal
import threading
from collections import deque
from dataclasses import asdict, replace
from time import monotonic

from flask import Flask, jsonify, render_template, request
from selenium.common.exceptions import TimeoutException, WebDriverException
from waitress import serve

from browser import browser, diagnose
from config import Config, LabError
from progress import capture
from storage import Stats, database
import variant_mail
import variant_products


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.confirmed = threading.Event()
        self.cancelled = threading.Event()
        self.thread = None
        self.running = False
        self.phase = 'idle'
        self.variant = None
        self.logs = deque(maxlen=500)
        self.stats = Stats()

    def emit(self, message):
        with self.lock:
            self.logs.append(message)

    def report(self, message):
        if self.cancelled.is_set():
            raise InterruptedError
        self.emit(message)

    def snapshot(self):
        with self.lock:
            return {'running': self.running, 'phase': self.phase, 'variant': self.variant,
                    'logs': list(self.logs), 'stats': asdict(self.stats),
                    'cancelling': self.cancelled.is_set() and self.running}

    def set_phase(self, phase):
        with self.lock:
            self.phase = phase

    def start(self, variant, limit, mailbox):
        with self.lock:
            if self.running:
                raise LabError('Сбор уже идёт. Дождитесь завершения или остановите его.')
            self.running = True
            self.phase = 'running'
            self.variant = variant
            self.logs.clear()
            self.stats = Stats()
            self.confirmed.clear()
            self.cancelled.clear()
            self.thread = threading.Thread(target=self.work, args=(variant, limit, mailbox), daemon=True)
            self.thread.start()

    def confirm(self):
        with self.lock:
            if not self.running or self.phase != 'login':
                raise LabError('Сейчас нет ожидающей входа почтовой сессии.')
            self.confirmed.set()

    def stop(self):
        self.cancelled.set()
        self.confirmed.set()

    def wait_for_login(self, driver, config):
        driver.get(variant_mail.LOGIN_URL)
        self.set_phase('login')
        self.emit('Войдите в свою почту в окне ниже. Затем нажмите «Я вошёл — собрать письма».')
        deadline = monotonic() + config.manual_timeout
        while monotonic() < deadline:
            if self.cancelled.is_set():
                raise InterruptedError
            if not self.confirmed.wait(timeout=min(1, max(0, deadline - monotonic()))):
                continue
            self.confirmed.clear()
            if self.cancelled.is_set():
                raise InterruptedError
            # Не трогаем браузер во время ручного ввода. Проверяем только по кнопке.
            state = variant_mail.auth_state(driver)
            if state and state[0] == 'inbox':
                driver.switch_to.default_content()
                self.set_phase('running')
                return
            self.emit('Входящие ещё не открыты. Завершите вход и подтверждения на сайте, затем нажмите кнопку снова.')
        raise LabError('Время входа истекло. Запустите почтовый вариант заново.')

    def work(self, variant, limit, mailbox):
        final_phase = 'done'
        try:
            config = replace(Config.from_env(), headless=(variant == 'products'))
            with capture(self.report), database(config) as db, browser(config) as driver:
                try:
                    if variant == 'mail':
                        self.wait_for_login(driver, config)
                        variant_mail.collect_mail(driver, config, mailbox, limit, db.emails, self.stats)
                    else:
                        self.emit(f'{variant_products.SITE}: {variant_products.SECTION}.')
                        variant_products.collect_products(driver, config, limit, db.products, self.stats)
                except (LabError, WebDriverException):
                    if not self.cancelled.is_set():
                        diagnose(driver, config, 'mail' if variant == 'mail' else 'products')
                    raise
        except InterruptedError:
            final_phase = 'cancelled'
            self.emit('Сбор остановлен. Уже сохранённые записи остаются в MongoDB.')
        except LabError as exc:
            final_phase = 'error'
            self.emit(f'Ошибка: {exc}')
        except TimeoutException:
            final_phase = 'error'
            self.emit('Время загрузки страницы истекло. Проверьте доступ к сайту и повторите запуск.')
        except WebDriverException:
            final_phase = 'error'
            self.emit('Ошибка браузера или доступа к сайту. Повторите запуск; технические детали скрыты.')
        except Exception:
            final_phase = 'error'
            self.emit('Не удалось выполнить сбор. Проверьте настройки приложения и повторите запуск.')
        finally:
            # Пароли, URL авторизации и содержимое писем в журнал не попадают.
            with capture(self.emit):
                self.stats.show()
            with self.lock:
                self.phase = final_phase
                self.running = False


app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=8192, TRUSTED_HOSTS=['localhost', '127.0.0.1', '[::1]'])
jobs = Jobs()
csrf_token = secrets.token_urlsafe(32)


@app.before_request
def check_request():
    if request.method == 'POST':
        token = request.headers.get('X-Lab-Token', '')
        if not hmac.compare_digest(token, csrf_token):
            return jsonify(error='Обновите страницу и повторите действие.'), 403


@app.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    return response


@app.get('/')
def index():
    return render_template('index.html', token=csrf_token, site=variant_products.SITE,
                           section=variant_products.SECTION)


@app.get('/health')
def health():
    return jsonify(ok=True)


@app.get('/api/status')
def status():
    return jsonify(jobs.snapshot())


@app.post('/api/start')
def start():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Некорректные параметры.'), 400
    variant = data.get('variant')
    limit = data.get('limit')
    mailbox = data.get('mailbox', '')
    if not isinstance(variant, str) or variant not in {'mail', 'products'} or type(limit) is not int or not 1 <= limit <= 10000:
        return jsonify(error='Выберите вариант и целый лимит от 1 до 10000.'), 400
    if not isinstance(mailbox, str):
        return jsonify(error='Некорректный адрес почты.'), 400
    mailbox = mailbox.strip().lower()
    if variant == 'mail':
        parts = mailbox.split('@')
        if (len(parts) != 2 or not parts[0] or len(mailbox) > 254 or any(c.isspace() for c in mailbox)
                or parts[1] not in {'mail.ru', 'bk.ru', 'list.ru', 'inbox.ru', 'internet.ru'}):
            return jsonify(error='Введите полный адрес своего ящика Mail.ru.'), 400
    try:
        jobs.start(variant, limit, mailbox)
    except LabError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(ok=True), 202


@app.post('/api/confirm')
def confirm():
    try:
        jobs.confirm()
    except LabError as exc:
        return jsonify(error=str(exc)), 409
    return jsonify(ok=True)


@app.post('/api/stop')
def stop():
    jobs.stop()
    return jsonify(ok=True)


def shutdown(signum, frame):
    jobs.stop()
    if jobs.thread:
        jobs.thread.join(timeout=50)
    raise SystemExit(0)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    serve(app, host='127.0.0.1', port=int(os.getenv('APP_PORT', '8000')), threads=4)
