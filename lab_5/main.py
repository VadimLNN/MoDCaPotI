"""Интерактивное меню лабораторной №5."""
import getpass
import warnings

from selenium.common.exceptions import TimeoutException, WebDriverException

from config import Config, LabError
import variant_mail
import variant_products

MENU = '''\nЛабораторная работа №5. Selenium
1 — Сбор входящих писем
2 — Сбор динамически загружаемых товаров
0 — Выход'''


def ask_limit(label, default):
    while True:
        raw = input(f'{label} [{default}]: ').strip()
        if not raw:
            return default
        try:
            value = int(raw)
            if 1 <= value <= 10000:
                return value
        except ValueError:
            pass
        print('Введите целое число от 1 до 10000 или Enter для значения по умолчанию.')


def ask_mailbox():
    while True:
        value = input('Логин Mail.ru (полный адрес): ').strip().lower()
        if value.count('@') == 1 and not any(c.isspace() for c in value):
            name, domain = value.split('@')
            if name and domain in {'mail.ru', 'bk.ru', 'list.ru', 'inbox.ru', 'internet.ru'}:
                return value
        print('Введите полный адрес своего ящика Mail.ru, например имя@mail.ru.')


def ask_password():
    while True:
        try:
            # Не допускаем fallback getpass к видимому вводу, если нет терминала.
            with warnings.catch_warnings():
                warnings.simplefilter('error', getpass.GetPassWarning)
                password = getpass.getpass('Пароль (ввод скрыт): ')
        except getpass.GetPassWarning:
            raise LabError('Нет терминала для скрытого пароля. Используйте docker compose run --rm python без -T.') from None
        if password:
            return password
        print('Пароль не может быть пустым.')


def main():
    while True:
        password = None
        try:
            print(MENU)
            choice = input('Выберите вариант: ').strip()
            if choice == '0':
                print('До свидания!')
                return 0
            if choice not in {'1', '2'}:
                print('Неверный выбор. Введите 1, 2 или 0.')
                continue
            config = Config.from_env()
            if choice == '1':
                mailbox = ask_mailbox()
                password = ask_password()
                limit = ask_limit('Максимальное количество писем', 10)
                variant_mail.run(config, mailbox, password, limit)
            else:
                print(f'Сайт: {variant_products.SITE}. Раздел: {variant_products.SECTION}.')
                print('Это разрешённая альтернатива М.Видео: каталог с динамической кнопкой Load More.')
                limit = ask_limit('Максимальное количество товаров', 20)
                variant_products.run(config, limit)
        except (KeyboardInterrupt, EOFError):
            print('\nРабота завершена пользователем.')
            return 0
        except LabError as exc:
            print(f'Ошибка: {exc}')
        except TimeoutException:
            print('Ошибка: время загрузки страницы истекло. Проверьте сеть и таймауты.')
        except WebDriverException:
            print('Ошибка браузера: проверьте Chromium/chromedriver и доступ к сайту. Технические детали скрыты для защиты учётных данных.')
        except (ValueError, OSError):
            print('Ошибка настроек или доступа к локальным файлам. Проверьте переменные окружения и пути браузера.')
        finally:
            password = None


if __name__ == '__main__':
    raise SystemExit(main())
