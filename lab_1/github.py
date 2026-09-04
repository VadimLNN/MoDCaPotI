# cd Desktop/study/MoDCaPotI/lab_1/ 
# source .venv/bin/activate.fish
# python github.py

import requests
import json

# input name userrepo
username = input()

# url gh
url = f"https://api.github.com/users/{username}/repos"

# response on GET gh
response = requests.get(url)

# convert to json
repositories = response.json()

# write in file
with open("github_repos.json", "w", encoding="utf-8") as file:
    json.dump(repositories, file, ensure_ascii=False, indent=4)

print("Данные сохранены в github_repos.json")