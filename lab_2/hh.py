import re
import time

import pandas as pd
import requests
from bs4 import BeautifulSoup

job_title = input("Введите должность: ").strip()
pages = int(input("Введите количество страниц: "))

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}

CURRENCIES = {"RUB", "USD", "EUR", "KZT", "BYR", "BYN"}


def parse_salary(card):
    """Извлекает минимальную и максимальную зарплату и валюту."""
    salary_from = None
    salary_to = None
    currency = None

    for data in card.select("data"):
        value = data.get("value")

        if not value:
            continue

        if value in CURRENCIES:
            currency = value
        elif value.isdigit():
            if salary_from is None:
                salary_from = int(value)
            elif salary_to is None:
                salary_to = int(value)

    return salary_from, salary_to, currency


def parse_page(url):
    """Загружает страницу HH и возвращает список вакансий."""
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=10
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    vacancy_cards = soup.select('[data-qa="vacancy-serp__vacancy"]')

    vacancies = []

    for card in vacancy_cards:
        title_element = card.select_one('[data-qa="serp-item__title"]')

        if not title_element:
            continue

        title = title_element.get_text(strip=True)
        link = title_element.get("href")

        salary_from, salary_to, currency = parse_salary(card)

        employer_element = card.select_one(
            '[data-qa="vacancy-serp__vacancy-employer"]'
        )
        employer = (
            employer_element.get_text(strip=True)
            if employer_element
            else None
        )

        area_element = card.select_one(
            '[data-qa="vacancy-serp__vacancy-address"]'
        )
        area = (
            area_element.get_text(strip=True)
            if area_element
            else None
        )

        vacancies.append({
            "title": title,
            "salary_from": salary_from,
            "salary_to": salary_to,
            "salary_currency": currency,
            "link": link,
            "site": "HH",
            "employer": employer,
            "area": area
        })

    return vacancies


all_vacancies = []

for page in range(pages):
    url = (
        "https://hh.ru/search/vacancy"
        f"?text={requests.utils.quote(job_title)}"
        f"&page={page}"
    )

    print(f"Обрабатывается страница {page + 1}...")

    try:
        vacancies = parse_page(url)
        all_vacancies.extend(vacancies)

        print(f"Найдено вакансий: {len(vacancies)}")

    except requests.RequestException as error:
        print(f"Ошибка при загрузке страницы: {error}")

    time.sleep(1)


df = pd.DataFrame(all_vacancies)

if not df.empty:
    df = df.drop_duplicates(subset="link")

print("\nИтоговый результат:")
display(df)

df.to_csv(
    "vacancies.csv",
    index=False,
    encoding="utf-8-sig"
)

print(f"\nВсего найдено вакансий: {len(df)}")
# print("Результат сохранён в vacancies.csv")