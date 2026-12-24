"""Configuration lue dans les variables d'environnement, jamais dans le code."""

import os
import sys
from dataclasses import dataclass, field
from datetime import datetime

# Début de la démo choisie à l'écran (ADR 0044) : toujours le même, pour la même semaine.
DEMO_START = datetime(2027, 1, 15, 9, 0)
# Références de la semaine de démo, connues aussi de la boutique factice.
WEEK_SKUS = ("HOOD-MOL-BLEU-48", "PANT-CRE-NOIR-40", "VEST-MOL-NUIT-50")
# Article à commander pendant la démo : la boutique a toutes ses références, l'atelier une seule.
WIDE_SKUS = tuple(
    f"PANT-LARGE-{color}-{size}"
    for color in ("BLANC", "NOIR", "BLEU")
    for size in (46, 48, 50, 52, 54)
)
DEMO_SKUS = (*WEEK_SKUS, *WIDE_SKUS)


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
    # Mode démo (ADR 0030) : heure de l'atelier au démarrage ; None = heure réelle.
    demo_now: datetime | None = None
    shop_url: str | None = None
    # Connexion de la propriétaire coupée (ADR 0034 point 7) : plan B du mode démo seulement.
    auth_disabled: bool = False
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


def _demo_now() -> datetime | None:
    raw = os.environ.get("ATELIER_DEMO_NOW")
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise SettingsError(f"ATELIER_DEMO_NOW must be like 2027-01-15T09:00, got {raw!r}") from exc
    if value.tzinfo is not None:
        raise SettingsError("ATELIER_DEMO_NOW is a workshop local time, without an offset")
    return value


AUTH_VALUES = ("active", "desactivee")


def _auth_disabled(locale: str, demo_now: datetime | None) -> bool:
    """`ATELIER_AUTH` : `active` par défaut ; `desactivee` refusée hors mode démo, comme une
    valeur inconnue (ADR 0034 point 7). Message du catalogue : il s'affiche au démarrage."""
    from atelier.i18n import translate

    raw = (os.environ.get("ATELIER_AUTH") or "active").strip()
    if raw not in AUTH_VALUES:
        raise SettingsError(translate(locale, "auth.error.auth_unknown", value=raw))
    if raw == "desactivee" and demo_now is None:
        raise SettingsError(translate(locale, "auth.error.auth_outside_demo"))
    return raw == "desactivee"


MODEL_KEY = "ANTHROPIC_API_KEY"


def _windows_user_variable(name: str) -> str | None:
    """Variable enregistrée du compte Windows : un programme lancé avant sa création, ou par un
    autre outil, ne la reçoit pas dans son environnement."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    return value if isinstance(value, str) else None


def model_api_key() -> str | None:
    """Clé du modèle (ADR 0033). La variable du processus gagne, même vide : vide veut dire
    « sans agent », exprès (tests, essais). Absente, celle du compte Windows. Jamais écrite
    ni affichée : elle ne sert qu'à créer le client."""
    if MODEL_KEY in os.environ:
        return os.environ[MODEL_KEY].strip() or None
    value = _windows_user_variable(MODEL_KEY)
    return value.strip() or None if value else None


def load_settings() -> Settings:
    shop_url = os.environ.get("ATELIER_SHOP_URL") or None
    shop_api_key = os.environ.get("ATELIER_SHOP_API_KEY") or None
    if shop_url and not shop_api_key:
        raise SettingsError("ATELIER_SHOP_URL is set but ATELIER_SHOP_API_KEY is missing")
    demo_now = _demo_now()
    locale = os.environ.get("ATELIER_LOCALE") or "fr"
    auth_disabled = _auth_disabled(locale, demo_now)
    demo_skus = tuple(
        sku.strip() for sku in os.environ.get("ATELIER_DEMO_SKUS", "").split(",") if sku.strip()
    )
    return Settings(
        demo_now=demo_now,
        database_url=os.environ.get("DATABASE_URL") or "sqlite:///./atelier.db",
        locale=locale,
        auth_disabled=auth_disabled,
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
        # En mode démo, ceux de la semaine fictive, pour que ses envois puissent partir.
        demo_skus=demo_skus or (DEMO_SKUS if demo_now else ()),
    )
