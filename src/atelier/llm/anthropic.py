"""Adaptateur Anthropic : le modèle principal, avec le SDK officiel."""

from typing import Any, Protocol

import anthropic
import httpx2

from atelier.llm.port import (
    Cause,
    Failure,
    ModelError,
    OnText,
    Reply,
    Request,
    Stop,
    Usage,
    error_detail,
)

# Cache de prompt (docs/CHOIX.md) : outils et consigne sont renvoyés à chaque appel, à
# l'identique. Un repère sur la consigne garde en cache outils + consigne, même quand le début de
# la conversation change ; le repère automatique (`cache_control` de la requête) garde aussi la
# conversation, relue à chaque étape de la boucle d'outils. Durée par défaut : 5 minutes.
CACHE: dict[str, str] = {"type": "ephemeral"}


class SDK(Protocol):
    """Ce qui est utilisé du client Anthropic ; un faux client le remplace en test."""

    @property
    def messages(self) -> Any: ...


def cached_system(text: str) -> list[dict[str, Any]]:
    """Consigne en un seul bloc, avec le repère de cache : tout changement d'un octet de la
    consigne ou des outils relit sans cache (rien de variable dans la consigne)."""
    return [{"type": "text", "text": text, "cache_control": CACHE}]


def _credit_too_low(error: Exception) -> bool:
    """Crédit épuisé : l'API répond 400 « credit balance is too low », sans type d'erreur à
    part. Seul le message le distingue d'une demande mal formée."""
    if not isinstance(error, anthropic.BadRequestError) or not isinstance(error.body, dict):
        return False
    detail = error.body.get("error")
    message = detail.get("message") if isinstance(detail, dict) else None
    return isinstance(message, str) and "credit balance" in message.lower()


# Panne du service au milieu d'une réponse déjà commencée : le code HTTP reste 200, seul le type
# de l'erreur la distingue.
STREAM_BUSY = {"overloaded_error", "api_error", "rate_limit_error", "timeout_error"}


def outage_cause(error: Exception) -> Cause:
    """Du plus précis au plus général. Les plafonds de dépense peuvent arriver en 429 : les
    tester avant la saturation."""
    if isinstance(error, TypeError | anthropic.CredentialsError):
        return "no_key"
    if isinstance(
        error,
        anthropic.PaymentRequiredError
        | anthropic.EnforcedSpendLimitReachedError
        | anthropic.ContractSpendLimitReachedError,
    ):
        return "no_credit"
    if _credit_too_low(error):
        return "no_credit"
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "key_refused"
    if isinstance(error, anthropic.RateLimitError):
        return "busy"
    if isinstance(error, anthropic.APIStatusError) and (
        error.status_code >= 500 or error.type in STREAM_BUSY
    ):
        return "busy"
    if isinstance(error, anthropic.APIConnectionError | httpx2.TransportError):
        return "offline"
    return "other"


def _block_dict(block: Any) -> dict[str, Any]:
    if isinstance(block, dict):
        return block
    data: dict[str, Any] = block.model_dump(mode="json", exclude_none=True)
    return data


def _count(usage: Any) -> Usage:
    return Usage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        # Absents ou nuls quand le cache n'a pas servi.
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
    )


_STOPS: dict[str, Stop] = {
    "tool_use": "tool_use",
    "max_tokens": "max_tokens",
    "refusal": "refusal",
}


class AnthropicModel:
    def __init__(self, sdk: SDK, model: str) -> None:
        self.sdk, self.name = sdk, model

    def complete(self, request: Request, on_text: OnText | None = None) -> Reply:
        options: dict[str, Any] = {}
        if request.timeout is not None:
            options["timeout"] = request.timeout
        try:
            with self.sdk.messages.stream(
                model=self.name,
                max_tokens=request.max_tokens,
                system=cached_system(request.system),
                tools=request.tools,
                tool_choice={"type": "auto"},
                messages=request.messages,
                output_config={"effort": request.effort},
                cache_control=CACHE,
                **options,
            ) as stream:
                written = ""
                for piece in stream.text_stream:
                    written += piece
                    if on_text is not None:
                        on_text(written)
                response = stream.get_final_message()
        # `AnthropicError` couvre `APIError` et les refus d'identifiant (`CredentialsError`) ; le
        # SDK lève `TypeError` quand aucune méthode d'authentification n'est trouvée. Une coupure
        # au milieu de la réponse arrive telle quelle : le SDK ne l'enveloppe pas.
        except (anthropic.AnthropicError, httpx2.TransportError, TypeError) as error:
            failure = Failure(self.name, outage_cause(error), error_detail(error))
            raise ModelError([failure]) from error
        if response.stop_reason == "schema_enforcement_failed":
            # Claude 5.6 : appel d'outil non conforme à son schéma. Rien n'en est utilisable, et
            # redemander peut réussir.
            raise ModelError([Failure(self.name, "busy", "schema_enforcement_failed")])
        return Reply(
            content=[_block_dict(b) for b in response.content],
            stop=_STOPS.get(response.stop_reason, "end"),
            usage=_count(response.usage),
            model=self.name,
        )
