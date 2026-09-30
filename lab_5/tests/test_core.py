"""Локальные проверки без сети и без почтового ящика."""
import io
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from unittest.mock import patch

import main
from config import LabError
from variant_mail import classify_auth_text, message_identity
from variant_products import normalize_url, parse_price


class PriceTests(unittest.TestCase):
    def test_formats(self):
        for text, expected in [('USD 228 511', '228511'), ('12\u00a0345,67 ₽', '12345.67'),
                               ('$1,299.95', '1299.95'), ('1.299,95 EUR', '1299.95'),
                               ('0', '0'), ('1\u202f000 руб.', '1000')]:
            with self.subTest(text=text):
                self.assertEqual(parse_price(text), Decimal(expected))

    def test_missing_or_ambiguous_is_null(self):
        for text in [None, '', 'по запросу', '12–15', 'от 200', '1,2,3', '-10']:
            self.assertIsNone(parse_price(text))


class IdentityTests(unittest.TestCase):
    def test_tracking_does_not_create_product_duplicates(self):
        self.assertEqual(normalize_url('https://webscraper.io/test-sites/product/car-c001/?utm_source=x#top'),
                         normalize_url('http://webscraper.io/test-sites/product/car-c001'))

    def test_external_product_link_rejected(self):
        with self.assertRaises(ValueError):
            normalize_url('https://other.example/product/1')

    def test_message_tracking_and_external_links(self):
        self.assertEqual(message_identity('https://e.mail.ru/inbox/0:123?x=1#top')[0],
                         message_identity('https://e.mail.ru/message/0:123/')[0])
        for url in ['https://other.example/message/123', 'https://e.mail.ru/inbox/',
                    'https://e.mail.ru/attachment/123']:
            self.assertIsNone(message_identity(url))

    def test_auth_outcomes_differ(self):
        self.assertEqual(classify_auth_text('Неверный пароль'), 'credentials')
        self.assertEqual(classify_auth_text('Введите код подтверждения'), 'challenge')
        self.assertEqual(classify_auth_text('Слишком много попыток'), 'blocked')
        self.assertIsNone(classify_auth_text('Загрузка'))


class MenuTests(unittest.TestCase):
    def test_invalid_choice_then_exit(self):
        with patch('builtins.input', side_effect=['?', '0']), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main.main(), 0)
        self.assertIn('Неверный выбор', out.getvalue())

    def test_eof_and_interrupt(self):
        for event in [EOFError, KeyboardInterrupt]:
            with patch('builtins.input', side_effect=event), redirect_stdout(io.StringIO()):
                self.assertEqual(main.main(), 0)

    def test_limit_validation(self):
        with patch('builtins.input', side_effect=['abc', '-1', '0', '10001', '3']), redirect_stdout(io.StringIO()):
            self.assertEqual(main.ask_limit('Лимит', 10), 3)
        with patch('builtins.input', return_value=''):
            self.assertEqual(main.ask_limit('Лимит', 10), 10)

    def test_products_do_not_ask_password_and_return_to_menu(self):
        with patch('builtins.input', side_effect=['2', '2', '0']), \
             patch('main.variant_products.run') as run, \
             patch('main.ask_password') as password, redirect_stdout(io.StringIO()):
            self.assertEqual(main.main(), 0)
            run.assert_called_once()
            password.assert_not_called()

    def test_failure_returns_to_menu(self):
        with patch('builtins.input', side_effect=['2', '2', '0']), \
             patch('main.variant_products.run', side_effect=LabError('Проверка ошибки')), \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main.main(), 0)
            self.assertIn('Проверка ошибки', out.getvalue())

    def test_password_never_falls_back_to_echo(self):
        import getpass
        import warnings
        def insecure_getpass(*args):
            warnings.warn('No terminal', getpass.GetPassWarning)
            return 'must-not-be-read'
        with patch('main.getpass.getpass', side_effect=insecure_getpass):
            with self.assertRaises(LabError):
                main.ask_password()


if __name__ == '__main__':
    unittest.main()
