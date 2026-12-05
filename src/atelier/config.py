"""Configuration lue dans les variables d'environnement, jamais dans le code."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    locale: str
    demo_skus: tuple[str, ...] = ()
    median_min_batches: int = 5
    default_batch_size: int = 10
    agent_model: str = "claude-sonnet-5-5"
    agent_max_steps: int = 6
    timezone: str = "Africa/Tunis"


class SettingsError(ValueError):
    """Variable d'environnement invalide : l'application refuse de démarrer."""


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name) or str(default)
    try:
        value = int(raw)
    except ValueError as exc:
        raise SettingsError(f"{name} must be an integer >= 1, got {raw!r}") from exc
    if value < 1:
        raise SettingsError(f"{name} must be an integer >= 1, got {raw!r}")
    return value


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or "sqlite:///./atelier.db",
        locale=os.environ.get("ATELIER_LOCALE") or "fr",
        # Nombre de lots mesurés d'une opération avant de remplacer l'estimation par la médiane.
        median_min_batches=_positive_int("ATELIER_MEDIAN_MIN_BATCHES", 5),
        # Taille de lot proposée après la coupe ; la propriétaire ajuste à l'écran.
        default_batch_size=_positive_int("ATELIER_DEFAULT_BATCH_SIZE", 10),
        # Modèle de l'agent, version fixée (ADR 0013) ; tout changement relance l'eval.
        agent_model=os.environ.get("ATELIER_AGENT_MODEL") or "claude-sonnet-5-5",
        # Nombre maximal d'appels au modèle pour un plan.
        agent_max_steps=_positive_int("ATELIER_AGENT_MAX_STEPS", 6),
        # Fuseau de l'atelier (nom IANA) : heures stockées en UTC, affichées dans ce fuseau.
        timezone=os.environ.get("ATELIER_TIMEZONE") or "Africa/Tunis",
        # SKU fictifs acceptés par la boutique factice, séparés par des virgules,
        # en attendant l'adaptateur HTTP (ADR 0018).
        demo_skus=tuple(
            sku.strip() for sku in os.environ.get("ATELIER_DEMO_SKUS", "").split(",") if sku.strip()
        ),
    )
