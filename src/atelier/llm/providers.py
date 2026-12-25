"""Quels modèles, dans quel ordre : le seul endroit qui assemble les adaptateurs (ADR 0063)."""

from atelier.config import Settings, load_settings, secret
from atelier.llm.anthropic import AnthropicModel
from atelier.llm.fallback import FallbackModel
from atelier.llm.openai_compatible import OpenAICompatibleModel, Provider
from atelier.llm.port import LanguageModel

# Offres gratuites, relevées le 25 décembre 2026, dans l'ordre d'essai. Une offre ne sert que si
# sa clé est donnée ; une clé porte le nom de l'atelier, pour ne jamais en prendre une par hasard.
GEMINI = Provider(
    id="gemini",
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    model="gemini-3.5-flash-lite",
    per_minute=15,
    sends_effort=True,
    # Valeur prévue par Google pour une étape reprise d'un autre modèle :
    # https://ai.google.dev/gemini-api/docs/generate-content/thought-signatures
    unsigned_call={"google": {"thought_signature": "skip_thought_signature_validator"}},
)
OPENROUTER = Provider(
    id="openrouter",
    base_url="https://openrouter.ai/api/v1",
    model="z-ai/glm-5.3:free",
    per_minute=20,
)
BACKUPS = {p.id: p for p in (GEMINI, OPENROUTER)}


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


def backup_model(provider: Provider, settings: Settings | None = None) -> LanguageModel | None:
    """Un modèle de secours ; None sans clé."""
    settings = settings or load_settings()
    key = secret(key_name(provider))
    if key is None:
        return None
    return OpenAICompatibleModel(provider, key, settings.backup_models.get(provider.id))


def default_model(settings: Settings | None = None) -> LanguageModel:
    """Ce que l'application utilise : Claude, puis les secours dont la clé est donnée.
    `RuntimeError` si aucun modèle n'est configuré : tout reste faisable par formulaire."""
    settings = settings or load_settings()
    backups = [m for p in BACKUPS.values() if (m := backup_model(p, settings)) is not None]
    models: list[LanguageModel] = []
    try:
        # Avec un relais, un seul nouvel essai : la propriétaire attend devant l'écran.
        client = anthropic_client(max_retries=1 if backups else 2)
        models.append(AnthropicModel(client, settings.agent_model))  # type: ignore[arg-type]
    except RuntimeError:
        if not backups:
            raise
    models += backups
    return models[0] if len(models) == 1 else FallbackModel(models)
