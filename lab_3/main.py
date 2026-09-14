import time

import requests
from bs4 import BeautifulSoup
from pymongo import MongoClient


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
    vacancy_cards = soup.select(
        '[data-qa="vacancy-serp__vacancy"]'
    )

    vacancies = []

    for card in vacancy_cards:
        title_element = card.select_one(
            '[data-qa="serp-item__title"]'
        )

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


def add_new_vacancies(collection, vacancies):
    """Добавляет в MongoDB только вакансии, которых ещё нет."""
    added_count = 0

    for vacancy in vacancies:
        existing_vacancy = collection.find_one(
            {"link": vacancy["link"]}
        )

        if existing_vacancy is None:
            collection.insert_one(vacancy)
            added_count += 1

    print(f"\nДобавлено новых вакансий: {added_count}")


def find_vacancies_by_salary(collection, salary):
    """Ищет вакансии, где salary_from или salary_to не меньше суммы."""
    vacancies = collection.find({
        "$or": [
            {"salary_from": {"$gte": salary}},
            {"salary_to": {"$gte": salary}}
        ]
    })

    print(f"\nВакансии с зарплатой не менее {salary}:\n")

    count = 0

    for vacancy in vacancies:
        print(
            f'Название: {vacancy["title"]}\n'
            f'Компания: {vacancy["employer"]}\n'
            f'Зарплата от: {vacancy["salary_from"]}\n'
            f'Зарплата до: {vacancy["salary_to"]}\n'
            f'Валюта: {vacancy["salary_currency"]}\n'
            f'Ссылка: {vacancy["link"]}\n'
        )

        count += 1

    if count == 0:
        print("Подходящие вакансии не найдены.")

    print(f"Всего найдено: {count}")


def main():
    job_title = input("Введите должность: ").strip()
    pages = int(input("Введите количество страниц: "))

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

    unique_vacancies = {
        vacancy["link"]: vacancy
        for vacancy in all_vacancies
    }

    all_vacancies = list(unique_vacancies.values())

    print(
        f"\nВсего уникальных вакансий найдено: "
        f"{len(all_vacancies)}"
    )

    client = MongoClient("mongodb://mongodb:27017")

    db = client["vacancies_db"]
    collection = db["vacancies"]

    add_new_vacancies(collection, all_vacancies)

    salary = int(
        input("\nВведите минимальную зарплату для поиска: ")
    )

    find_vacancies_by_salary(collection, salary)

    client.close()


if __name__ == "__main__":
    main()
