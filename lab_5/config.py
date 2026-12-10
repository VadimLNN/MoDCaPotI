"""Настройки запуска. Обычный запуск не требует .env."""
import os
from dataclasses import dataclass


class LabError(Exception):
    """Сообщение об ошибке без паролей и технических подробностей."""


@dataclass(frozen=True)
class Config:
    mongo_uri: str = 'mongodb://127.0.0.1:27018/'
    mongo_db: str = 'lab5'
    headless: bool = True
    wait_timeout: int = 20
    page_timeout: int = 45
    run_timeout: int = 180
    manual_timeout: int = 180
    load_attempts: int = 30
    stall_attempts: int = 3

    @classmethod
    def from_env(cls):
        headless = os.getenv('HEADLESS', 'true').lower()
        if headless not in {'true', 'false', '1', '0'}:
            raise LabError('HEADLESS: допустимы true/false или 1/0.')
        return cls(
            mongo_uri=os.getenv('MONGO_URI', cls.mongo_uri),
            mongo_db=os.getenv('MONGO_DB', cls.mongo_db),
            headless=headless in {'true', '1'},
        )
