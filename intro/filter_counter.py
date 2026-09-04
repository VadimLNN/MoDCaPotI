import re
import pprint

# open read file
with open("alice_utf8.txt", "r", encoding="utf-8") as file:
    text = file.read().lower()

# sequences letters 
words = re.findall(r"[а-яёa-z]+", text)

# dictionary
word_count = {}

# count
for word in words:
    word_count[word] = word_count.get(word, 0) + 1

# sort by second element = counter
sorted_word_count = dict(
    sorted(word_count.items(), key=lambda item: item[1], reverse=True)
)

# write in file
with open("word_statistics.txt", "w", encoding="utf-8") as file:
    pprint.pprint(
        sorted_word_count,
        stream=file,
        sort_dicts=False
    )


