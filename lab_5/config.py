"""Настройки из окружения и .env; учётные данные сюда не попадают."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


class LabError(Exception):
    """Безопасное для вывода пользователю сообщение."""


def positive_int(name, default):
    try:
        value = int(os.getenv(name, str(default)))
        if value <= 0:
            raise ValueError
        return value
    except ValueError:
        raise LabError(f"Настройка {name} должна быть положительным целым числом.") from None


def boolean(name, default):
    value = os.getenv(name, str(default)).lower()
    if value not in {"true", "false", "1", "0"}:
        raise LabError(f"Настройка {name}: допустимы true/false или 1/0.")
    return value in {"true", "1"}


@dataclass(frozen=True)
class Config:
    mongo_uri: str
    mongo_db: str
    headless: bool
    wait_timeout: int
    page_timeout: int
    run_timeout: int
    manual_timeout: int
    load_attempts: int
    stall_attempts: int
    mongo_timeout: int
    diagnostics: bool

    @classmethod
    def from_env(cls):
        load_dotenv(Path(__file__).with_name('.env'))
        return cls(
            os.getenv('MONGO_URI', 'mongodb://127.0.0.1:27018/'),
            os.getenv('MONGO_DB', 'lab5'), boolean('HEADLESS', True),
            positive_int('WAIT_TIMEOUT', 20), positive_int('PAGE_TIMEOUT', 45),
            positive_int('RUN_TIMEOUT', 180), positive_int('MANUAL_TIMEOUT', 180),
            positive_int('LOAD_ATTEMPTS', 30), positive_int('STALL_ATTEMPTS', 3),
            positive_int('MONGO_TIMEOUT', 15), boolean('DIAGNOSTICS', False),
        )
