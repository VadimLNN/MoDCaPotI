import os

import scrapy
from instagrapi import Client

from instagram_parser.items import ProfileItem, RelationItem


class InstagramSpider(scrapy.Spider):
    name = "instagram"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.success_count = 0
        self.error_count = 0

        session_id = os.getenv("INSTAGRAM_SESSION_ID")

        if not session_id:
            raise RuntimeError(
                "INSTAGRAM_SESSION_ID не найден в .env"
            )

        print()
        print("Авторизация в Instagram...")

        self.ig = Client()

        try:
            self.ig.login_by_sessionid(session_id)

        except Exception as error:
            raise RuntimeError(
                f"Ошибка авторизации: {error}"
            ) from error

        print("Авторизация: OK")
        print()

    async def start(self):
        raw = input(
            "Введите Instagram ник или несколько "
            "ников через запятую: "
        ).strip()

        if not raw:
            print("Пользователи не указаны.")
            return

        usernames = []

        for value in raw.split(","):
            username = value.strip().lstrip("@")

            if username and username not in usernames:
                usernames.append(username)

        if len(usernames) < 2:
            print()
            print(
                "Внимание: для лабораторной "
                "нужно минимум 2 пользователя."
            )
            print(
                "Для тестирования одного пользователя "
                "это нормально."
            )

        print()
        print("Исследуемые пользователи:")

        for username in usernames:
            print(f"  @{username}")

        print()

        for username in usernames:
            for item in self.process_user(username):
                yield item

    def process_user(self, username):
        print("=" * 60)
        print(f"Профиль: @{username}")

        try:
            user = self.ig.user_info_by_username(username)

        except Exception as error:
            self.error_count += 1

            print("Статус: ОШИБКА")
            print(f"Причина: {error}")
            print("=" * 60)

            return

        user_id = str(user.pk)

        print("Статус: OK")
        print(f"ID:     {user_id}")
        print(f"Ник:    @{user.username}")
        print(f"Имя:    {user.full_name}")

        print(
            f"Профиль: "
            f"{'закрытый' if user.is_private else 'открытый'}"
        )

        print(
            f"Подписчиков: "
            f"{user.follower_count}"
        )

        print(
            f"Подписок:    "
            f"{user.following_count}"
        )

        self.success_count += 1

        yield ProfileItem(
            user_id=user_id,
            username=user.username,
            full_name=user.full_name,
            profile_pic_url=str(user.profile_pic_url),
        )

        # ===================================================
        # ПОДПИСЧИКИ
        # ===================================================

        print()
        print("Получение подписчиков...")

        try:
            followers = self.ig.user_followers(
                user_id,
                amount=0,
            )

            print(
                f"Получено подписчиков: "
                f"{len(followers)}"
            )

            for follower_id, follower in followers.items():

                follower_id = str(follower_id)

                print(
                    f"  @{follower.username} "
                    f"[{follower_id}]"
                )

                yield ProfileItem(
                    user_id=follower_id,
                    username=follower.username,
                    full_name=follower.full_name,
                    profile_pic_url=str(
                        follower.profile_pic_url
                    ),
                )

                yield RelationItem(
                    owner_id=user_id,
                    owner_username=user.username,
                    related_user_id=follower_id,
                    related_username=follower.username,
                    relation="follower",
                )

        except Exception as error:
            print(
                f"Не удалось получить подписчиков: "
                f"{error}"
            )

        # ===================================================
        # ПОДПИСКИ
        # ===================================================

        print()
        print("Получение подписок...")

        try:
            following = self.ig.user_following(
                user_id,
                amount=0,
            )

            print(
                f"Получено подписок: "
                f"{len(following)}"
            )

            for following_id, following_user in following.items():

                following_id = str(following_id)

                print(
                    f"  @{following_user.username} "
                    f"[{following_id}]"
                )

                yield ProfileItem(
                    user_id=following_id,
                    username=following_user.username,
                    full_name=following_user.full_name,
                    profile_pic_url=str(
                        following_user.profile_pic_url
                    ),
                )

                yield RelationItem(
                    owner_id=user_id,
                    owner_username=user.username,
                    related_user_id=following_id,
                    related_username=following_user.username,
                    relation="following",
                )

        except Exception as error:
            print(
                f"Не удалось получить подписки: "
                f"{error}"
            )

        print("=" * 60)
        print()

    def closed(self, reason):
        print()
        print("=" * 60)
        print("РЕЗУЛЬТАТ")
        print("=" * 60)

        print(
            f"Успешно обработано: "
            f"{self.success_count}"
        )

        print(
            f"Ошибок:              "
            f"{self.error_count}"
        )

        print("=" * 60)