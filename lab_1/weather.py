# cd Desktop/study/MoDCaPotI/lab_1/ 
# source .venv/bin/activate.fish
# python weather.py

import os
import json
import requests

# key from env
api_key = os.getenv("OPENWEATHER_API_KEY")

# write user city
city = input("Введите город: ").strip()

# available cities
# Novosibirsk
# Moscow
# Saint Petersburg
# Kazan
# Omsk
# Tomsk
# Barnaul
# Krasnoyarsk
# Yekaterinburg
# Sochi
# Berlin
# London
# Paris
# Rome
# Madrid
# Prague

# url weather
url = "https://api.openweathermap.org/data/2.5/weather"

# openwather API request parameters
params = {
    "q": city,
    "appid": api_key,
    "units": "metric",
    "lang": "ru"
}

# response on get weather
response = requests.get(url, params=params)

# data from weather to json
data = response.json()

# write data in file
with open("weather.json", "w", encoding="utf-8") as file:
    json.dump(data, file, ensure_ascii=False, indent=4)

# reaction to the response
if response.status_code == 200:
    print(f"Погода для города {city} сохранена в weather.json")
else:
    print(f"Ошибка: {response.status_code}")
    print(data)

