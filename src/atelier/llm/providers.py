"""Quels modèles, dans quel ordre : le seul endroit qui assemble les adaptateurs (ADR 0063)."""

from contextlib import suppress
from dataclasses import dataclass

from atelier.config import MODEL_KEY, Settings, load_settings, secret
from atelier.llm.anthropic import AnthropicModel
from atelier.llm.fallback import FallbackModel
from atelier.llm.openai_compatible import OpenAICompatibleModel, Provider
from atelier.llm.port import LanguageModel
from atelier.pricing import Price, price_of

# Offres gratuites, relevées le 25 décembre 2026 (NVIDIA : 1er janvier 2027), dans l'ordre
# d'essai. Une offre ne sert que si sa clé est donnée ; une clé porte le nom de l'atelier, pour
# ne jamais en prendre une par hasard.
GEMINI = Provider(
    id="gemini",
    name="Gemini",
    key_url="https://aistudio.google.com/apikey",
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    model="gemini-3.5-flash-lite",
    per_minute=15,
    effort_models=("gemini-3.5-flash-lite",),
    # Valeur prévue par Google pour une étape reprise d'un autre modèle :
    # https://ai.google.dev/gemini-api/docs/generate-content/thought-signatures
    unsigned_call={"google": {"thought_signature": "skip_thought_signature_validator"}},
)
OPENROUTER = Provider(
    id="openrouter",
    name="OpenRouter",
    key_url="https://openrouter.ai/settings/keys",
    base_url="https://openrouter.ai/api/v1",
    model="z-ai/glm-5.3:free",
    per_minute=20,
)
# Offre d'essai : données personnelles et usage réel interdits par NVIDIA (ADR 0069).
NVIDIA = Provider(
    id="nvidia",
    name="NVIDIA",
    key_url="https://build.nvidia.com",
    base_url="https://integrate.api.nvidia.com/v1",
    model="nvidia/nemotron-3-ultra-550b-a55b",
    per_minute=40,
    others=("z-ai/glm-5.3-flash", "moonshotai/kimi-k3.1-pro"),
    effort_models=("nvidia/nemotron-3-ultra-550b-a55b",),
)
BACKUPS = {p.id: p for p in (GEMINI, OPENROUTER, NVIDIA)}

# Modèles Claude proposés dans « Paramètres », en plus de celui de `ATELIER_AGENT_MODEL`.
CLAUDE_KEYS = "https://platform.claude.com/settings/keys"
CLAUDE = ("claude-sonnet-5-5", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-opus-5-6")
NAMES = {
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-sonnet-5-6": "Claude Sonnet 5.6",
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "claude-opus-5-6": "Claude Opus 5.6",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
    "z-ai/glm-5.3:free": "GLM 5.3 (OpenRouter)",
    "nvidia/nemotron-3-ultra-550b-a55b": "Nemotron 3 Ultra (NVIDIA)",
    "z-ai/glm-5.3-flash": "GLM 5.3 Flash (NVIDIA)",
    "moonshotai/kimi-k3.1-pro": "Kimi K3.1 Pro (NVIDIA)",
}
# Eval réelle acceptée avec les consignes en cours (docs/eval/) : à compléter après chaque eval.
CHECKED = {"claude-sonnet-5-5"}


def key_name(provider: Provider) -> str:
    return f"ATELIER_{provider.id.upper()}_API_KEY"


def anthropic_client(*, max_retries: int = 2) -> object:
    """Client du SDK. Clé : variable du processus, sinon celle du compte Windows (ADR 0033)."""
    import anthropic

    from atelier.config import model_api_key

    key = model_api_key()
    client = (
        anthropic.Anthropic(api_key=key, max_retries=max_retries)
        if key
        else anthropic.Anthropic(max_retries=max_retries)
    )
    # Sans clé, le SDK crée le client mais l'appel lève une `TypeError` (pas une `APIError`) :
    # on refuse ici le client.
    if not (client.api_key or client.auth_token or getattr(client, "credentials", None)):
        raise RuntimeError("no Anthropic credentials configured")
    return client


def main_model(settings: Settings | None = None) -> LanguageModel:
    """Le modèle principal seul, sans relais ; `RuntimeError` sans clé."""
    settings = settings or load_settings()
    return AnthropicModel(anthropic_client(), settings.agent_model)  # type: ignore[arg-type]


def backup_model(
    provider: Provider, settings: Settings | None = None, model: str | None = None
) -> LanguageModel | None:
    """Un modèle de secours, celui du réglage ou de la fiche si `model` est vide ; None sans clé."""
    settings = settings or load_settings()
    key = secret(key_name(provider))
    if key is None:
        return None
    return OpenAICompatibleModel(provider, key, model or settings.backup_models.get(provider.id))


@dataclass(frozen=True)
class Choice:
    """Un modèle que la propriétaire peut choisir à l'écran « Paramètres »."""

    model: str
    name: str
    price: Price | None  # None : tarif inconnu
    checked: bool  # eval réelle acceptée


def _choice(model: str) -> Choice:
    return Choice(model, NAMES.get(model, model), price_of(model), model in CHECKED)


@dataclass(frozen=True)
class Source:
    """Un fournisseur à l'écran « Paramètres », avec ou sans sa clé. La clé n'y est jamais :
    seulement le nom de sa variable."""

    name: str
    key_name: str
    key_url: str
    ready: bool  # clé donnée
    models: list[Choice]


def sources(settings: Settings | None = None) -> list[Source]:
    """Claude d'abord, puis les secours dans l'ordre d'essai (ADR 0071)."""
    settings = settings or load_settings()
    ready = False
    with suppress(RuntimeError):
        anthropic_client()
        ready = True
    claude = [_choice(m) for m in dict.fromkeys((settings.agent_model, *CLAUDE))]
    found = [Source("Claude", MODEL_KEY, CLAUDE_KEYS, ready, claude)]
    for p in BACKUPS.values():
        names = dict.fromkeys((settings.backup_models.get(p.id) or p.model, *p.others))
        ready = secret(key_name(p)) is not None
        found.append(Source(p.name, key_name(p), p.key_url, ready, [_choice(m) for m in names]))
    return found


def available_models(settings: Settings | None = None) -> list[Choice]:
    """Ceux dont la clé est donnée ; le modèle réglé dans `ATELIER_AGENT_MODEL` d'abord."""
    return [model for source in sources(settings) if source.ready for model in source.models]


def default_model(settings: Settings | None = None, chosen: str | None = None) -> LanguageModel:
    """Ce que l'application utilise : le modèle choisi à l'écran, puis Claude, puis les secours
    dont la clé est donnée. Un choix qui n'est plus disponible est ignoré.
    `RuntimeError` si aucun modèle n'est configuré : tout reste faisable par formulaire."""
    settings = settings or load_settings()
    backups: list[LanguageModel] = []
    for provider in BACKUPS.values():
        if (backup := backup_model(provider, settings)) is None:
            continue
        # Les autres modèles du fournisseur ne servent que choisis : un seul relais par clé.
        if chosen in provider.others and chosen != backup.name:
            backups += [m for m in (backup_model(provider, settings, chosen),) if m is not None]
        backups.append(backup)
    models: list[LanguageModel] = []
    try:
        # Avec un relais, un seul nouvel essai : la propriétaire attend devant l'écran.
        client = anthropic_client(max_retries=1 if backups else 2)
        claude = [settings.agent_model]
        if chosen in CLAUDE and chosen != settings.agent_model:
            claude.insert(0, chosen)
        models += [AnthropicModel(client, name) for name in claude]  # type: ignore[arg-type]
    except RuntimeError:
        if not backups:
            raise
    models += backups
    models.sort(key=lambda m: m.name != chosen)  # tri stable : le reste garde son ordre
    return models[0] if len(models) == 1 else FallbackModel(models)
