"""Agent de planification : boucle d'outils écrite ici (ADR 0013), fournisseur isolé (ADR 0063).

- Outils en lecture seule sur une photo de l'atelier (`Snapshot`) : l'agent n'écrit rien.
- Le plan sort par l'outil `submit_plan` (schéma strict), puis validé par Pydantic.
- Limite d'étapes, tokens relevés à chaque appel, transcription gardée pour le rejeu.
- La boucle ne connaît que le contrat `llm.port` : ni fournisseur, ni nom de modèle.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from atelier.clock import to_local
from atelier.llm.port import LanguageModel, ModelError, Request, Usage
from atelier.planning.schemas import CODE_ONLY, PlanProposal, Snapshot

SUBMIT = "submit_plan"
# Effort du modèle, écrit ici plutôt que laissé à sa valeur par défaut, qui peut changer d'un
# modèle à l'autre ; comme le modèle (ADR 0013), tout changement relance l'eval.
AGENT_EFFORT = "medium"

SYSTEM_TEMPLATE = """Tu construis le plan de travail d'un atelier de confection.
Une carte est une coupe (cutting), un lot sur une opération (batch) ou une retouche (rework :
pièces abîmées à reprendre sur une opération, sans étape ni numéro de lot) ; tu affectes
chaque carte « à faire » ou « en cours » à une ouvrière, désignée par son champ code, avec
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
Si les délais sont impossibles, écris-le dans alerts : ne réorganise pas en silence."""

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
        "description": "Ouvrières : présence, sortie en cours, opérations, coupe, carte en cours.",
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


@dataclass(kw_only=True)
class TokenCount:
    """Tokens relevés à chaque appel. `input_tokens` : entrée lue sans cache (plein tarif) ;
    `cache_read_tokens` : lue dans le cache ; `cache_write_tokens` : écrite dans le cache."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def add(self, usage: Usage) -> None:
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        self.cache_read_tokens += usage.cache_read_tokens
        self.cache_write_tokens += usage.cache_write_tokens

    def tokens(self) -> dict[str, int]:
        """Pour le journal et le rapport d'eval."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
        }


@dataclass
class LoopResult[T: BaseModel](TokenCount):
    """Résultat d'une boucle d'outils : sortie validée (ou None), erreur, étapes, tokens."""

    output: T | None
    error: str | None
    steps: int
    model: str = ""  # celui qui a répondu en dernier (relais : ADR 0063)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    outage: str | None = None  # cause de « unavailable », la même que dans le chat
    outage_detail: str | None = None


@dataclass
class AgentResult(TokenCount):
    proposal: PlanProposal | None
    error: str | None
    steps: int
    model: str = ""  # celui qui a répondu en dernier (relais : ADR 0063)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    outage: str | None = None  # cause de « unavailable », la même que dans le chat
    outage_detail: str | None = None


def _tool_output(name: str, snapshot: Snapshot) -> str:
    if name == "list_workers":
        return json.dumps([w.model_dump(mode="json") for w in snapshot.workers])
    return json.dumps([c.model_dump(mode="json", exclude=set(CODE_ONLY)) for c in snapshot.cards])


def run_tool_loop[T: BaseModel](
    client: LanguageModel,
    *,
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
    result: LoopResult[T] = LoopResult(
        output=None, error=None, steps=0, model=client.name, transcript=messages
    )
    for _ in range(max_steps):
        result.steps += 1
        try:
            reply = client.complete(
                Request(system=system, messages=messages, tools=tools, effort=AGENT_EFFORT)
            )
        except ModelError as error:
            result.error = "unavailable"
            result.outage = error.cause
            result.outage_detail = error.detail
            return result
        result.model = reply.model
        result.add(reply.usage)
        content = reply.content
        messages.append({"role": "assistant", "content": content})
        if reply.stop == "refusal":
            result.error = "refusal"
            return result

        if reply.stop == "max_tokens":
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
    client: LanguageModel,
    *,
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
        model=loop.model,
        **loop.tokens(),
        transcript=loop.transcript,
        outage=loop.outage,
        outage_detail=loop.outage_detail,
    )
