"""Public t.me/s previews only; no account or Telethon session needed."""
from datetime import datetime
from urllib.parse import urljoin, urlsplit, parse_qs

import requests
from bs4 import BeautifulSoup

from collectors.telegram import channels
from collectors.web import Client, SourceError, error_name, result
from processing.posts import split_post
from processing.normalization import utcnow

SOURCE = 'Telegram Web'


def parse_page(html, channel, filters):
    soup = BeautifulSoup(html, 'html.parser')
    messages = soup.select('.tgme_widget_message[data-post]')
    if not messages:
        raise SourceError('Public preview unavailable')
    rows, posts, latest, seen = [], 0, None, set()
    for message in messages:
        post = message['data-post']
        if post in seen:
            continue
        seen.add(post)
        time = message.select_one('time[datetime]')
        body = message.select_one('.tgme_widget_message_text')
        if not time:
            continue
        date = datetime.fromisoformat(time['datetime'].replace('Z','+00:00'))
        latest = max(latest or date.isoformat(), date.isoformat())
        if not body:
            continue
        posts += 1
        links = [(a.get('href',''),a.get_text(' ',strip=True)) for a in body.select('a[href]')]
        for br in body.select('br'):
            br.replace_with('\n')
        text = body.get_text('',strip=False)
        parsed = split_post(text,links,post.split('/')[-1],channel,date,filters,SOURCE)
        rows.extend(parsed or [{'_rejected':True}])
    link = soup.select_one('a.tme_messages_more[href]')
    before = parse_qs(urlsplit(link['href']).query).get('before',[None])[0] if link else None
    if before and not before.isdigit():
        raise SourceError('Invalid pagination cursor')
    return rows, before, posts, latest


def collect(config, filters):
    rows, outcomes = [], []
    stop = False
    with Client(config) as client:
        for channel in channels(config):
            status = dict(channel=channel,status='ok',received=0,last_success=None,errors=[],latest_post=None)
            if stop:
                status.update(status='skipped',errors=['RateLimited'])
                outcomes.append(status)
                continue
            before, visited, channel_rows = None, set(), []
            try:
                for page in range(config['pages']):
                    url = f'https://t.me/s/{channel}'
                    response = client.get(url, params={'before':before} if before else {})
                    batch,cursor,count,latest = parse_page(response.text,channel,filters)
                    channel_rows.extend(batch)
                    status['received'] += count
                    status['latest_post'] = max(status['latest_post'] or '',latest or '') or None
                    if not cursor or cursor in visited:
                        break
                    visited.add(cursor)
                    before = cursor
                status['last_success'] = utcnow()
            except (requests.RequestException, ValueError, KeyError) as error:
                status.update(status='partial' if channel_rows else 'error',errors=[error_name(error)])
                stop = getattr(getattr(error,'response',None),'status_code',None) in (403,429)
            rows.extend(channel_rows)
            outcomes.append(status)
    errors = [f"{s['channel']}: {error}" for s in outcomes for error in s['errors']]
    output = result(rows,errors)
    output['channels'] = outcomes
    output['posts_received'] = sum(s['received'] for s in outcomes)
    return output
