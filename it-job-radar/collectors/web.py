"""Small shared public HTTP client: robots, pacing, bounded transient retries."""
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

AGENT = 'ITJobRadar/1.0 (+https://github.com/VadimLNN/MoDCaPotI)'


class SourceError(ValueError):
    pass


class Client:
    def __init__(self, config):
        self.config = config
        self.session = requests.Session()
        self.session.headers['User-Agent'] = AGENT
        self.robots = {}
        self.last = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.session.close()

    def request(self, url, **kwargs):
        for attempt in range(2):
            time.sleep(max(0, self.config['interval'] - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                response = self.session.get(url, timeout=(10, self.config['timeout']), **kwargs)
            except (requests.Timeout, requests.ConnectionError):
                if attempt:
                    raise
                time.sleep(2)
                continue
            if response.status_code in (429, 502, 503, 504) and not attempt:
                retry = response.headers.get('Retry-After', '5')
                if not retry.isdigit() or int(retry) > 60:
                    response.raise_for_status()
                time.sleep(int(retry))
                continue
            response.raise_for_status()
            return response
        raise SourceError('Requests exhausted')

    def get(self, url, **kwargs):
        parts = urlsplit(url)
        origin = f'{parts.scheme}://{parts.netloc}'
        if origin not in self.robots:
            parser = RobotFileParser()
            try:
                response = self.request(origin + '/robots.txt')
                parser.parse(response.text.splitlines())
            except requests.HTTPError as error:
                if error.response.status_code != 404:
                    raise
                parser.parse([])
            self.robots[origin] = parser
        parser = self.robots[origin]
        if not parser.can_fetch(AGENT, url):
            raise SourceError('RobotsDisallowed')
        delay = parser.crawl_delay(AGENT)
        if delay:
            time.sleep(max(0, delay - (time.monotonic() - self.last)))
        return self.request(url, **kwargs)


def error_name(error):
    status = getattr(getattr(error, 'response', None), 'status_code', None)
    return type(error).__name__ + (f' HTTP {status}' if status else '')


def result(items, errors, **extra):
    return dict(items=items, status='partial' if items and errors else 'error' if errors else 'ok',
                errors=errors, channels=[], **extra)
