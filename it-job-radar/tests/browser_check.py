"""Optional Chromium smoke check. Run separately; Playwright is a test-only dependency."""
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]


def main():
    from playwright.sync_api import sync_playwright
    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / 'docs'))
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    output = ROOT / '.local/previews'
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={'width': 1440, 'height': 1100})
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(base + '/?demo=1')
            page.wait_for_function("document.querySelectorAll('.metric').length === 6")
            assert 'ДЕМОНСТРАЦИЯ' in page.locator('#status').inner_text()
            assert page.locator('.vacancy').count() == 12
            assert page.evaluate('Object.keys(charts).length') == 6
            page.wait_for_timeout(1200)  # Let Chart.js finish its initial animation before capture.
            page.screenshot(path=str(output / 'desktop.png'), full_page=True)
            page.locator('a[data-page="vacancies"]').click()
            page.locator('#query').fill('DevOps')
            assert page.locator('.vacancy').count() == 1
            page.locator('button[type="reset"]').click()
            page.wait_for_function("document.querySelectorAll('.vacancy').length === 12")
            page.locator('#filter-work_format').select_option('Office')
            assert page.locator('.vacancy').count() == 3
            page.locator('button[type="reset"]').click()
            page.wait_for_function("document.querySelectorAll('.vacancy').length === 12")
            page.locator('#filter-currency').select_option('RUB')
            page.locator('#min-salary').fill('250000')
            assert page.locator('.vacancy').count() == 3
            page.locator('button[type="reset"]').click()
            page.locator('#theme').click()
            assert page.locator('body').evaluate("el=>el.classList.contains('dark')")
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_function("document.querySelectorAll('.vacancy').length === 12")
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=str(output / 'mobile-dark.png'), full_page=True)
            page.locator('a[data-page="sources"]').click()
            assert page.locator('#source-list article').count() == 2
            page.goto(base + '/')
            page.wait_for_function("!document.getElementById('status').textContent.includes('Загрузка')")
            assert 'ДЕМОНСТРАЦИЯ' not in page.locator('#status').inner_text()
            real = json.loads((ROOT / 'docs/data/snapshot.json').read_text())
            assert page.locator('.vacancy').count() == min(30, len(real['vacancies']))
            page.locator('a[data-page="vacancies"]').click()
            if any(v.get('market')=='Unknown' for v in real['vacancies']):
                page.locator('#filter-market').select_option('Unknown')
                assert page.locator('.vacancy').count()==min(30,sum(v.get('market')=='Unknown' for v in real['vacancies']))
                assert 'География не подтверждена' in page.locator('.vacancy').first.inner_text()
            page.locator('a[data-page="sources"]').click()
            assert page.locator('#source-list article').count() == len(real['sources'])
            # Render a partial Telegram result without requiring an account.
            partial_snapshot = json.loads(json.dumps(real))
            partial_snapshot['sources'] = [dict(source='Telegram', status='partial', channels=[dict(
                channel='test_jobs', status='error', received=0, last_success=None,
                errors=['FloodWaitError'], retry_after_seconds=120)])]
            page.route('**/data/snapshot.json', lambda route: route.fulfill(json=partial_snapshot))
            page.reload()
            page.wait_for_function("document.getElementById('source-list').textContent.includes('FloodWaitError')")
            assert 'частично' in page.locator('#source-list').inner_text().lower()
            # HTML-like source content must remain text, even when injected through JSON.
            snapshot = json.loads((ROOT / 'docs/demo/snapshot.json').read_text())
            snapshot['vacancies'][0]['title'] = '<img src=x onerror=alert(1)> Test vacancy'
            page.route('**/demo/snapshot.json', lambda route: route.fulfill(json=snapshot))
            page.goto(base + '/?demo=1#vacancies')
            page.wait_for_function("document.querySelectorAll('.vacancy').length === 12")
            assert page.locator('.vacancy img').count() == 0
            assert '<img' in page.locator('.vacancy h2').first.inner_text()
            assert not errors, errors
            browser.close()
        print('Chromium: charts, demo/real separation, search, filters, reset, theme, mobile layout and XSS passed.')
    finally:
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()
