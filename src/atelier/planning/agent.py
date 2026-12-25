"""Agent de planification : SDK Anthropic direct, boucle d'outils écrite ici (ADR 0013).

- Outils en lecture seule sur une photo de l'atelier (`Snapshot`) : l'agent n'écrit rien.
- Le plan sort par l'outil `submit_plan` (schéma strict), puis validé par Pydantic.
- Limite d'étapes, tokens relevés à chaque appel, transcription gardée pour le rejeu.
- Pas de repli automatique vers un autre modèle : la version est fixée, tout changement
  de modèle relance l'eval (ADR 0013).
"""

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic
import httpx2
from pydantic import BaseModel, ValidationError

from atelier.clock import to_local
from atelier.planning.schemas import CODE_ONLY, PlanProposal, Snapshot

SUBMIT = "submit_plan"
# Effort du modèle, écrit ici plutôt que laissé à sa valeur par défaut, qui peut changer d'un
# modèle à l'autre ; comme le modèle (ADR 0013), tout changement relance l'eval.
AGENT_EFFORT = "medium"
# Cache de prompt (docs/CHOIX.md) : outils et consigne sont renvoyés à chaque appel, à
# l'identique. Un repère sur la consigne garde en cache outils + consigne, même quand le début de
# la conversation change ; le repère automatique (`cache_control` de la requête) garde aussi la
# conversation, relue à chaque étape de la boucle d'outils. Durée par défaut : 5 minutes.
CACHE: dict[str, str] = {"type": "ephemeral"}

SYSTEM_TEMPLATE = """Tu construis le plan de travail d'un atelier de confection.
Une carte est une coupe (cutting), un lot sur une opération (batch) ou une retouche (rework :
pièces abîmées à reprendre sur une opération, sans étape ni numéro de lot) ; tu affectes
chaque carte « à faire » ou « en cours » à une ouvrière, désignée uniquement par son code, avec
une position dans sa file (0 = maintenant).

Contraintes vérifiées par le code ; un plan qui en viole une est refusé :
- n'affecter que des ouvrières présentes et compétentes (coupe : can_cut ; lot et
  retouche : opération dans ses opérations) ; une ouvrière sortie (out) n'est pas présente ;
- un lot suit l'ordre des opérations (step) : l'étape suivante d'un même lot vient après ;
- chaque carte apparaît une seule fois ; aucune n'est oubliée ; une carte ne reste non
  affectée que si aucune ouvrière présente n'a la compétence, si l'étape précédente du
  lot reste non affectée, ou si elle est bloquée, avec la raison ;
- une carte bloquée (blocked donne la cause) n'est affectée à personne, sauf si elle est
  déjà en cours ; ne retiens jamais une carte pour un blocage que blocked n'indique pas :
  signale-le dans alerts ;
- une carte en cours reste à l'ouvrière qui l'a commencée, en tête de sa file.
- une carte en pause (held_by) reste à cette ouvrière, avant ses cartes à faire, si elle
  est présente ; si elle est absente, affecte la carte à une ouvrière présente et compétente,
  ou laisse-la non affectée avec la raison.

Règles de la propriétaire, à appliquer dans cet ordre :
{rules}

Un imprévu signalé par la propriétaire peut accompagner la demande : tiens-en compte sans
enfreindre les contraintes ci-dessus.

Lis la situation avec list_workers et list_cards, puis appelle {submit} une seule fois.
Si les délais sont impossibles, écris-le dans alerts : ne réorganise pas en silence.
N'écris jamais de nom de personne."""

_ASSIGNMENT = {
    "type": "object",
    "properties": {
        "card_id": {"type": "integer"},
        "worker_code": {"type": "string"},
        "position": {"type": "integer"},
    },
    "required": ["card_id", "worker_code", "position"],
    "additionalProperties": False,
}
_UNASSIGNED = {
    "type": "object",
    "properties": {"card_id": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["card_id", "reason"],
    "additionalProperties": False,
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_workers",
        "description": "Ouvrières par code : présence, sortie en cours, opérations, coupe, "
        "carte en cours.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_cards",
        "description": "Cartes à faire ou en cours : ordre, urgence, échéance, opération, étape, "
        "lot, quantité, minutes estimées, blocage déclaré.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": SUBMIT,
        "description": "Soumet le plan complet. À appeler une seule fois, à la fin.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "assignments": {"type": "array", "items": _ASSIGNMENT},
                "unassigned": {"type": "array", "items": _UNASSIGNED},
                "alerts": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
            },
            "required": ["assignments", "unassigned", "alerts", "summary"],
            "additionalProperties": False,
        },
    },
]


class MessagesAPI(Protocol):
    def create(self, **kwargs: Any) -> Any: ...

    def stream(self, **kwargs: Any) -> Any: ...


class AgentClient(Protocol):
    """Ce que l'agent utilise du client Anthropic ; un faux client le remplace en test."""

    @property
    def messages(self) -> MessagesAPI: ...


def cached_system(text: str) -> list[dict[str, Any]]:
    """Consigne en un seul bloc, avec le repère de cache : tout changement d'un octet de la
    consigne ou des outils relit sans cache (rien de variable dans la consigne)."""
    return [{"type": "text", "text": text, "cache_control": CACHE}]


@dataclass(kw_only=True)
class TokenCount:
    """Tokens relevés à chaque appel. `input_tokens` : entrée lue sans cache (plein tarif) ;
    `cache_read_tokens` : lue dans le cache ; `cache_write_tokens` : écrite dans le cache."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def add(self, usage: Any) -> None:
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        # Absents ou nuls quand le cache n'a pas servi.
        self.cache_read_tokens += getattr(usage, "cache_read_input_tokens", None) or 0
        self.cache_write_tokens += getattr(usage, "cache_creation_input_tokens", None) or 0

    def tokens(self) -> dict[str, int]:
        """Pour le journal et le rapport d'eval."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
        }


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


def outage_cause(error: Exception) -> str:
    """Cause affichée par le mode secours ; du plus précis au plus général. Les plafonds de
    dépense peuvent arriver en 429 : les tester avant la saturation."""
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


def outage_detail(error: Exception) -> str:
    """Erreur exacte de l'API, pour le journal et l'eval ; jamais montrée à la propriétaire."""
    return f"{type(error).__name__} : {' '.join(str(error).split())}"[:500]


@dataclass
class LoopResult[T: BaseModel](TokenCount):
    """Résultat d'une boucle d'outils : sortie validée (ou None), erreur, étapes, tokens."""

    output: T | None
    error: str | None
    steps: int
    transcript: list[dict[str, Any]] = field(default_factory=list)
    outage: str | None = None  # cause de « unavailable », la même que dans le chat
    outage_detail: str | None = None


@dataclass
class AgentResult(TokenCount):
    proposal: PlanProposal | None
    error: str | None
    steps: int
    transcript: list[dict[str, Any]] = field(default_factory=list)
    outage: str | None = None  # cause de « unavailable », la même que dans le chat
    outage_detail: str | None = None


def _block_dict(block: Any) -> dict[str, Any]:
    if isinstance(block, dict):
        return block
    data: dict[str, Any] = block.model_dump(mode="json", exclude_none=True)
    return data


def _tool_output(name: str, snapshot: Snapshot) -> str:
    if name == "list_workers":
        return json.dumps([w.model_dump(mode="json") for w in snapshot.workers])
    return json.dumps([c.model_dump(mode="json", exclude=set(CODE_ONLY)) for c in snapshot.cards])


def run_tool_loop[T: BaseModel](
    client: AgentClient,
    *,
    model: str,
    system: str,
    first_message: str,
    tools: list[dict[str, Any]],
    submit: str,
    output_model: type[T],
    snapshot: Snapshot,
    max_steps: int,
) -> LoopResult[T]:
    """Boucle commune : outils de lecture sur la photo, sortie par l'outil `submit` validée
    par Pydantic. L'agent n'écrit rien ; la transcription complète est gardée pour le rejeu."""
    messages: list[dict[str, Any]] = [{"role": "user", "content": first_message}]
    result: LoopResult[T] = LoopResult(output=None, error=None, steps=0, transcript=messages)
    for _ in range(max_steps):
        result.steps += 1
        try:
            response = client.messages.create(
                model=model,
                max_tokens=16000,
                system=cached_system(system),
                tools=tools,
                tool_choice={"type": "auto"},
                messages=messages,
                output_config={"effort": AGENT_EFFORT},
                cache_control=CACHE,
            )
        # `AnthropicError` couvre `APIError` et les refus d'identifiant (`CredentialsError`) ;
        # le SDK lève `TypeError` quand aucune méthode d'authentification n'est trouvée.
        except (anthropic.AnthropicError, TypeError) as error:
            result.error = "unavailable"
            result.outage = outage_cause(error)
            result.outage_detail = outage_detail(error)
            return result
        result.add(response.usage)
        content = [_block_dict(b) for b in response.content]
        messages.append({"role": "assistant", "content": content})
        if response.stop_reason == "refusal":
            result.error = "refusal"
            return result

        if response.stop_reason == "max_tokens":
            result.error = "max_tokens"
            return result

        tool_results: list[dict[str, Any]] = []
        output: T | None = None
        for block in content:
            if block.get("type") != "tool_use":
                continue
            name, use_id = block["name"], block["id"]
            if name == submit:
                try:
                    output = output_model.model_validate(block["input"])
                    text, is_error = "Reçu.", False
                except ValidationError:
                    text, is_error = "Sortie illisible : respecter le schéma.", True
            elif name in {"list_workers", "list_cards"}:
                text, is_error = _tool_output(name, snapshot), False
            else:
                text, is_error = "Outil inconnu.", True
            item: dict[str, Any] = {"type": "tool_result", "tool_use_id": use_id, "content": text}
            if is_error:
                item["is_error"] = True
            tool_results.append(item)
        if tool_results:
            # Chaque appel d'outil reçoit sa réponse, même au dernier tour (transcription complète).
            messages.append({"role": "user", "content": tool_results})
        else:
            messages.append(
                {"role": "user", "content": f"Appelle {submit} avec la réponse complète."}
            )
        if output is not None:
            result.output = output
            return result
    result.error = "max_steps"
    return result


def run_agent(
    client: AgentClient,
    *,
    model: str,
    rules: str,
    snapshot: Snapshot,
    max_steps: int,
    context: str | None = None,
) -> AgentResult:
    """Plan de travail. `context` : imprévu reformulé, questions et réponse (tâche 2.3)."""
    # Heure de l'atelier pour le modèle ; la photo, elle, garde l'heure UTC stockée.
    first = f"Construis le plan pour {to_local(snapshot.at).isoformat()}."
    if context:
        first += f"\n\n{context}"
    loop = run_tool_loop(
        client,
        model=model,
        system=SYSTEM_TEMPLATE.format(rules=rules, submit=SUBMIT),
        first_message=first,
        tools=TOOLS,
        submit=SUBMIT,
        output_model=PlanProposal,
        snapshot=snapshot,
        max_steps=max_steps,
    )
    return AgentResult(
        proposal=loop.output,
        error=loop.error,
        steps=loop.steps,
        **loop.tokens(),
        transcript=loop.transcript,
        outage=loop.outage,
        outage_detail=loop.outage_detail,
    )
