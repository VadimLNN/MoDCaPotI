"""Веб-валидация, последовательный запуск и изоляция журналов."""
import io
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import webapp
from progress import capture, report


class WebTests(unittest.TestCase):
    def setUp(self):
        self.client = webapp.app.test_client()
        self.headers = {'X-Lab-Token': webapp.csrf_token}

    def test_page_and_status(self):
        page = self.client.get('/')
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b'type="password"', page.data)
        self.assertEqual(page.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.client.get('/api/status').status_code, 200)

    def test_post_requires_page_token(self):
        self.assertEqual(self.client.post('/api/start', json={'variant':'products','limit':5}).status_code, 403)

    def test_invalid_limits_and_payloads(self):
        for limit in [0, -1, 10001, True, '10', 1.5, None]:
            response = self.client.post('/api/start', json={'variant':'products','limit':limit}, headers=self.headers)
            self.assertEqual(response.status_code, 400)
        for variant in [{}, [], 'unknown']:
            self.assertEqual(self.client.post('/api/start', json={'variant':variant,'limit':2}, headers=self.headers).status_code, 400)

    def test_valid_job_and_conflict(self):
        with patch.object(webapp.jobs, 'start') as start:
            response = self.client.post('/api/start', json={'variant':'products','limit':7}, headers=self.headers)
            self.assertEqual(response.status_code, 202)
            start.assert_called_once_with('products', 7, '')
        jobs = webapp.Jobs()
        jobs.running = True
        with self.assertRaises(webapp.LabError):
            jobs.start('products', 7, '')

    def test_mailbox_validation(self):
        for mailbox in ['wrong', 'name@example.org', '', {'mail':'test'}]:
            self.assertEqual(self.client.post('/api/start', json={'variant':'mail','limit':2,'mailbox':mailbox}, headers=self.headers).status_code, 400)
        with patch.object(webapp.jobs, 'start') as start:
            self.assertEqual(self.client.post('/api/start', json={'variant':'mail','limit':2,'mailbox':' NAME@MAIL.RU '}, headers=self.headers).status_code, 202)
            start.assert_called_once_with('mail', 2, 'name@mail.ru')

    def test_login_confirmation_only_during_login(self):
        jobs = webapp.Jobs()
        with self.assertRaises(webapp.LabError):
            jobs.confirm()
        jobs.running = True
        jobs.phase = 'login'
        jobs.confirm()
        self.assertTrue(jobs.confirmed.is_set())

    def test_progress_capture_is_thread_local(self):
        output = []
        terminal = io.StringIO()
        with redirect_stdout(terminal), capture(output.append):
            report('worker message')
            other = threading.Thread(target=lambda: report('other thread'))
            other.start()
            other.join()
        self.assertEqual(output, ['worker message'])
        self.assertIn('other thread', terminal.getvalue())

    def test_untrusted_host_is_rejected(self):
        self.assertEqual(self.client.get('/', headers={'Host':'foreign.example'}).status_code, 400)


if __name__ == '__main__':
    unittest.main()
