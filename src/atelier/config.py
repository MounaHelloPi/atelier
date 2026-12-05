"""Configuration lue dans les variables d'environnement, jamais dans le code."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    locale: str


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or "sqlite:///./atelier.db",
        locale=os.environ.get("ATELIER_LOCALE") or "fr",
    )
