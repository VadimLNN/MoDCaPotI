"""Public HTML pages only. Private /json and /rest routes are not used."""
import re
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from collectors.habr import jobposting
from collectors.web import Client, SourceError, error_name, result
from processing import extraction as ex

BASE = 'https://geekjob.ru'
SOURCE = 'GeekJob'


def parse_list(html):
    soup = BeautifulSoup(html,'html.parser')
    links = list(dict.fromkeys(urljoin(BASE,a['href']) for a in soup.select('a[href]')
                              if re.match(r'^/vacancy/[\w-]+/?$',a['href'])))
    next_link = soup.select_one('a[rel="next"][href]')
    if not next_link:
        next_link = next((a for a in soup.select('a[href]') if re.search(r'следующ|далее|next|→|»',a.get_text(),re.I)),None)
    next_url = urljoin(BASE,next_link['href']) if next_link else None
    if next_url and urlsplit(next_url).netloc != 'geekjob.ru':
        raise SourceError('Invalid pagination host')
    if not links:
        raise SourceError('No public vacancy links')
    return links,next_url


def parse_detail(html,url):
    soup = BeautifulSoup(html,'html.parser')
    ld = jobposting(html) or {}
    title = ld.get('title') or (soup.h1.get_text(' ',strip=True) if soup.h1 else None)
    if not title:
        raise SourceError('Missing vacancy title')
    description = ld.get('description') or (soup.select_one('[itemprop="description"]') or soup.select_one('main') or soup).get_text('\n',strip=True)
    company = ld.get('hiringOrganization') or {}
    location = ld.get('jobLocation') or []
    location = location if isinstance(location,list) else [location]
    cities,countries = [],[]
    for loc in location:
        address = loc.get('address',{})
        if isinstance(address,str):cities.append(address)
        else:
            if address.get('addressLocality'):cities.append(address['addressLocality'])
            c=address.get('addressCountry')
            if isinstance(c,dict):c=c.get('name')
            if c:countries.append(c)
    date = ld.get('datePosted')
    if not date:
        time = soup.select_one('time[datetime], meta[itemprop="datePosted"]')
        date = time.get('datetime',time.get('content')) if time else None
    if date and len(date)==10:date += 'T00:00:00+00:00'
    low,high,currency = ex.salary(soup.get_text(' ',strip=True))
    return dict(id=url.rstrip('/').split('/')[-1],title=title,company=company.get('name'),description=description,
                city=', '.join(cities) or None,country=countries[0] if len(set(countries))==1 else None,
                salary_min=low,salary_max=high,currency=currency,skills=[],work_format=ex.work_format(description),
                source=SOURCE,url=url,published_at=date)


def collect(config):
    rows,errors,seen = [],[],set()
    url=BASE+'/vacancies'
    with Client(config) as client:
        for page in range(config['pages']):
            try:
                links,next_url=parse_list(client.get(url).text)
                fresh=[link for link in links if link not in seen]
                if not fresh:break
                for link in fresh:
                    if len(rows)>=config['max_details']:return result(rows,errors)
                    seen.add(link)
                    rows.append(parse_detail(client.get(link).text,link))
                if not next_url:break
                url=next_url
            except (requests.RequestException,ValueError,KeyError) as error:
                errors.append(error_name(error));break
    return result(rows,errors)
