"""Configuration lue dans les variables d'environnement, jamais dans le code."""

import os
import sys
from dataclasses import dataclass, field

# Références des données de départ, connues aussi de la boutique factice.
WEEK_SKUS = ("HOOD-MOL-BLEU-48", "PANT-CRE-NOIR-40", "VEST-MOL-NUIT-50")
# Article sans commande au départ : la boutique a toutes ses références, l'atelier une seule.
WIDE_SKUS = tuple(
    f"PANT-LARGE-{color}-{size}"
    for color in ("BLANC", "NOIR", "BLEU")
    for size in (46, 48, 50, 52, 54)
)
STARTING_SKUS = (*WEEK_SKUS, *WIDE_SKUS)


@dataclass(frozen=True)
class Settings:
    database_url: str
    locale: str
    shop_skus: tuple[str, ...] = ()
    median_min_batches: int = 5
    default_batch_size: int = 10
    agent_model: str = "claude-sonnet-5-5"
    agent_max_steps: int = 6
    # Modèle de secours choisi par fournisseur (ADR 0063) ; absent : celui de sa fiche.
    backup_models: dict[str, str] = field(default_factory=dict)
    exit_replan_minutes: int = 30
    timezone: str = "Africa/Tunis"
    shop_url: str | None = None
    # Secret : jamais affiché, ni dans `repr` (journaux d'erreur) ni dans le journal.
    shop_api_key: str | None = field(default=None, repr=False)
    # Atelier joignable depuis internet (ADR 0057) : protections en plus, jamais en moins.
    hosted: bool = False
    # Secret : permet de créer le premier mot de passe à distance.
    setup_code: str | None = field(default=None, repr=False)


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


# Base de l'atelier de Docker, vue du poste (`compose.yaml`) : une commande lancée hors de Docker
# agit sur le même atelier, jamais sur une base à part (ADR 0054).
DEFAULT_DATABASE_URL = "postgresql+psycopg://atelier:atelier@127.0.0.1:5433/atelier"


DRIVER = "postgresql+psycopg://"


def with_driver(url: str) -> str:
    """Adresse copiée telle quelle chez un hébergeur (`postgresql://…`), avec notre pilote."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return DRIVER + url.removeprefix(prefix)
    return url


def _database_url() -> str:
    url = with_driver(os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL)
    if not url.startswith(DRIVER):
        # L'adresse n'est pas répétée : elle peut contenir un mot de passe.
        raise SettingsError("DATABASE_URL must start with postgresql+psycopg://")
    return url


MIN_SETUP_CODE = 20


def _hosted() -> bool:
    raw = (os.environ.get("ATELIER_HOSTED") or "").strip().lower()
    if raw not in ("", "oui"):
        # Une faute de frappe ne doit pas ouvrir l'atelier sans ses protections.
        raise SettingsError(f"ATELIER_HOSTED must be empty or 'oui', got {raw!r}")
    return raw == "oui"


def _setup_code() -> str | None:
    code = (os.environ.get("ATELIER_SETUP_CODE") or "").strip()
    if code and len(code) < MIN_SETUP_CODE:
        raise SettingsError(f"ATELIER_SETUP_CODE must have at least {MIN_SETUP_CODE} characters")
    return code or None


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


def secret(name: str) -> str | None:
    """Clé d'un modèle (ADR 0033). La variable du processus gagne, même vide : vide veut dire
    « sans ce modèle », exprès (tests, essais). Absente, celle du compte Windows. Jamais écrite
    ni affichée : elle ne sert qu'à créer le client."""
    if name in os.environ:
        return os.environ[name].strip() or None
    value = _windows_user_variable(name)
    return value.strip() or None if value else None


def model_api_key() -> str | None:
    return secret(MODEL_KEY)


def load_settings() -> Settings:
    shop_url = os.environ.get("ATELIER_SHOP_URL") or None
    shop_api_key = os.environ.get("ATELIER_SHOP_API_KEY") or None
    if shop_url and not shop_api_key:
        raise SettingsError("ATELIER_SHOP_URL is set but ATELIER_SHOP_API_KEY is missing")
    shop_skus = tuple(
        sku.strip() for sku in os.environ.get("ATELIER_SHOP_SKUS", "").split(",") if sku.strip()
    )
    return Settings(
        database_url=_database_url(),
        locale=os.environ.get("ATELIER_LOCALE") or "fr",
        # Nombre de lots mesurés d'une opération avant de remplacer l'estimation par la médiane.
        median_min_batches=_positive_int("ATELIER_MEDIAN_MIN_BATCHES", 5),
        # Taille de lot proposée après la coupe ; la propriétaire ajuste à l'écran.
        default_batch_size=_positive_int("ATELIER_DEFAULT_BATCH_SIZE", 10),
        # Modèle de l'agent, version fixée (ADR 0013) ; tout changement relance l'eval.
        agent_model=os.environ.get("ATELIER_AGENT_MODEL") or "claude-sonnet-5-5",
        backup_models={
            provider: model
            for provider in ("gemini", "openrouter", "nvidia")
            if (model := (os.environ.get(f"ATELIER_{provider.upper()}_MODEL") or "").strip())
        },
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
        # Par défaut, ceux des données de départ, pour que leurs envois puissent partir.
        shop_skus=shop_skus or STARTING_SKUS,
        # Internet (ADR 0057) : « oui » chez l'hébergeur, vide sur le poste.
        hosted=_hosted(),
        setup_code=_setup_code(),
    )
