"""Configuration lue dans les variables d'environnement, jamais dans le code."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    locale: str
    demo_skus: tuple[str, ...] = ()


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or "sqlite:///./atelier.db",
        locale=os.environ.get("ATELIER_LOCALE") or "fr",
        # SKU fictifs acceptés par la boutique factice, séparés par des virgules,
        # en attendant l'adaptateur HTTP (ADR 0018).
        demo_skus=tuple(
            sku.strip() for sku in os.environ.get("ATELIER_DEMO_SKUS", "").split(",") if sku.strip()
        ),
    )
