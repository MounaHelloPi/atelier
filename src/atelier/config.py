"""Configuration lue dans les variables d'environnement, jamais dans le code."""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str
    locale: str
    demo_skus: tuple[str, ...] = ()
    median_min_batches: int = 5
    default_batch_size: int = 10
    agent_model: str = "claude-sonnet-5-5"
    agent_max_steps: int = 6
    exit_replan_minutes: int = 30
    timezone: str = "Africa/Tunis"
    shop_url: str | None = None
    # Secret : jamais affiché, ni dans `repr` (journaux d'erreur) ni dans le journal.
    shop_api_key: str | None = field(default=None, repr=False)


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
    shop_url = os.environ.get("ATELIER_SHOP_URL") or None
    shop_api_key = os.environ.get("ATELIER_SHOP_API_KEY") or None
    if shop_url and not shop_api_key:
        raise SettingsError("ATELIER_SHOP_URL is set but ATELIER_SHOP_API_KEY is missing")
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
        # Minutes de sortie sans retour avant qu'un nouveau plan soit demandé à l'agent.
        exit_replan_minutes=_positive_int("ATELIER_EXIT_REPLAN_MINUTES", 30),
        # Fuseau de l'atelier (nom IANA) : heures stockées en UTC, affichées dans ce fuseau.
        timezone=os.environ.get("ATELIER_TIMEZONE") or "Africa/Tunis",
        # Boutique (ADR 0018) : adresse définie = adaptateur HTTP ; sinon adaptateur en mémoire.
        shop_url=shop_url,
        shop_api_key=shop_api_key,
        # SKU fictifs acceptés par l'adaptateur en mémoire, séparés par des virgules.
        demo_skus=tuple(
            sku.strip() for sku in os.environ.get("ATELIER_DEMO_SKUS", "").split(",") if sku.strip()
        ),
    )
