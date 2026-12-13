"""Imprévus (tâche 2.3, ADR 0022) : texte libre de la propriétaire, lu par l'agent, puis plan.

Parcours : la propriétaire décrit l'imprévu ; l'agent le reformule et pose ses questions sur ce
qui manque ; elle répond une seule fois ; l'agent propose un plan qui en tient compte, vérifié
par le code et validé par elle, comme tout plan.

Garde-fou : le modèle ne reçoit que des codes d'ouvrières. Un texte (imprévu ou réponse) qui
contient le prénom d'une ouvrière est refusé avant tout envoi et n'est pas enregistré ; rien
n'est remplacé automatiquement. La comparaison ignore la casse, les accents et les tirets.
"""

from dataclasses import dataclass
from datetime import date, datetime

from pydantic import Field
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.events import record_event
from atelier.models import Event, Incident, IncidentStatus
from atelier.names import contains_worker_name
from atelier.planning.agent import TOOLS, AgentClient, AgentResult, LoopResult, run_tool_loop
from atelier.planning.schemas import Snapshot, _Frozen
from atelier.planning.service import (
    Decision,
    PlanningInput,
    ask_agent,
    build_snapshot,
    prepare_planning,
    record_decision,
)

SUBMIT_INCIDENT = "submit_incident"
MAX_TEXT = 2000

INCIDENT_SYSTEM = f"""Tu aides la propriétaire d'un atelier de confection à traiter un imprévu.
Elle l'a décrit en texte libre. Lis la situation de l'atelier avec list_workers et list_cards
si c'est utile, puis appelle {SUBMIT_INCIDENT} une seule fois avec :
- reformulation : l'imprévu en une à trois phrases factuelles, sans rien inventer ni supposer ;
- questions : seulement ce qui manque pour refaire le plan et que ni le texte ni les outils ne
  disent (durée, opérations ou lots touchés, ouvrières concernées par leur code). Liste vide si
  rien ne manque, trois questions au plus. Ne fais pas confirmer ce qui est déjà dit ; ne demande
  pas comment réorganiser le travail : c'est le rôle du plan, proposé ensuite.
Ne propose pas de plan ici. Ne demande jamais de motif personnel. N'écris jamais de nom de
personne : les ouvrières sont désignées par leur code."""

_SUBMIT_TOOL = {
    "name": SUBMIT_INCIDENT,
    "description": "Soumet la reformulation de l'imprévu et les questions. Une seule fois.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "reformulation": {"type": "string"},
            "questions": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["reformulation", "questions"],
        "additionalProperties": False,
    },
}
INCIDENT_TOOLS = [t for t in TOOLS if t["name"] != "submit_plan"] + [_SUBMIT_TOOL]


class IncidentReading(_Frozen):
    """Sortie de l'agent pour un imprévu, validée par Pydantic."""

    reformulation: str = Field(min_length=1, max_length=1000)
    questions: list[str] = Field(default=[], max_length=3)


class IncidentError(ValueError):
    """Saisie ou étape impossible ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


class NameInTextError(IncidentError):
    """Le texte contient le prénom d'une ouvrière : rien n'est envoyé ni enregistré."""

    def __init__(self) -> None:
        super().__init__("incident.error.name")


def check_text(session: Session, text: str, *, required: bool) -> str:
    text = text.strip()
    if required and not text:
        raise IncidentError("incident.error.empty")
    if len(text) > MAX_TEXT:
        raise IncidentError("incident.error.too_long")
    if contains_worker_name(session, text):
        raise NameInTextError()
    return text


# Saisie ------------------------------------------------------------------------------
def report_incident(
    session: Session, text: str, *, at: datetime, day_incomplete: bool, actor: str
) -> Incident:
    text = check_text(session, text, required=True)
    incident = Incident(at=at, day=workshop_day(at), text=text, day_incomplete=False)
    session.add(incident)
    session.flush()
    record_event(
        session,
        kind="incident.reported",
        entity="incident",
        entity_id=incident.id,
        actor=actor,
        payload={"text": text},
    )
    if day_incomplete:
        mark_day_incomplete(session, incident, actor=actor)
    return incident


def mark_day_incomplete(session: Session, incident: Incident, *, actor: str) -> None:
    """Journée « à compléter » : gardée comme donnée, sans effet pour la démo (ADR 0024)."""
    if incident.day_incomplete:
        return
    incident.day_incomplete = True
    session.flush()
    record_event(
        session,
        kind="incident.day_incomplete",
        entity="incident",
        entity_id=incident.id,
        actor=actor,
        payload={"day": incident.day.isoformat()},
    )


def incomplete_days(session: Session) -> list[date]:
    rows = session.query(Incident.day).filter_by(day_incomplete=True).distinct()
    return sorted(day for (day,) in rows)


# Lecture par l'agent ---------------------------------------------------------------------
# Comme pour le plan : photo lue dans une transaction courte, appel au modèle hors transaction
# (la base n'est pas verrouillée, les pointages restent libres), puis trace.
@dataclass(frozen=True)
class ReadingInput:
    incident_id: int
    text: str
    snapshot: Snapshot


def prepare_reading(
    session: Session, incident: Incident, *, at: datetime, min_batches: int
) -> ReadingInput:
    if incident.status is IncidentStatus.PLANNED:
        raise IncidentError("incident.error.done")
    return ReadingInput(
        incident_id=incident.id,
        text=incident.text,
        snapshot=build_snapshot(session, at, min_batches=min_batches),
    )


def ask_reading(
    client: AgentClient, reading: ReadingInput, *, model: str, max_steps: int
) -> LoopResult[IncidentReading]:
    return run_tool_loop(
        client,
        model=model,
        system=INCIDENT_SYSTEM,
        first_message=f"Imprévu signalé par la propriétaire :\n{reading.text}",
        tools=INCIDENT_TOOLS,
        submit=SUBMIT_INCIDENT,
        output_model=IncidentReading,
        snapshot=reading.snapshot,
        max_steps=max_steps,
    )


def record_reading(
    session: Session,
    reading: ReadingInput,
    loop: LoopResult[IncidentReading],
    *,
    model: str,
    max_steps: int,
) -> str | None:
    """Trace la lecture (rejouable) ; renvoie le code d'erreur (« unavailable »…) ou None."""
    incident = session.get(Incident, reading.incident_id)
    if incident is None or incident.status is IncidentStatus.PLANNED:
        raise IncidentError("incident.error.done")
    event = record_event(
        session,
        kind="incident.read",
        entity="incident",
        entity_id=incident.id,
        actor="agent",
        payload={
            "model": model,
            "max_steps": max_steps,
            "steps": loop.steps,
            "input_tokens": loop.input_tokens,
            "output_tokens": loop.output_tokens,
            "error": loop.error,
            "text": reading.text,
            "snapshot": reading.snapshot.model_dump(mode="json"),
            "output": loop.output.model_dump(mode="json") if loop.output else None,
            "transcript": loop.transcript,
        },
    )
    session.flush()
    if loop.output is not None:
        incident.reformulation = loop.output.reformulation
        incident.questions = list(loop.output.questions)
        incident.status = IncidentStatus.READ
        incident.reading_event_id = event.id
        session.flush()
    return loop.error


def read_incident(
    session: Session,
    client: AgentClient,
    incident: Incident,
    *,
    at: datetime,
    model: str,
    max_steps: int,
    min_batches: int,
) -> str | None:
    """Raccourci (tests, scripts) : préparer, demander, tracer dans la même session."""
    reading = prepare_reading(session, incident, at=at, min_batches=min_batches)
    loop = ask_reading(client, reading, model=model, max_steps=max_steps)
    return record_reading(session, reading, loop, model=model, max_steps=max_steps)


def replay_reading(session: Session, event_id: int) -> IncidentReading:
    """Rejoue la sortie tracée de l'agent : même entrée, même validation."""
    event = session.get(Event, event_id)
    if event is None or event.kind != "incident.read" or event.payload.get("output") is None:
        raise LookupError(event_id)
    return IncidentReading.model_validate(event.payload["output"])


# Réponse et plan ---------------------------------------------------------------------------
def planning_context(incident: Incident) -> str:
    lines = [f"Imprévu signalé par la propriétaire, reformulé : {incident.reformulation}"]
    for question in incident.questions:
        lines.append(f"Question : {question}")
    if incident.answer:
        lines.append(f"Réponse de la propriétaire : {incident.answer}")
    return "\n".join(lines)


@dataclass(frozen=True)
class IncidentPlanning:
    incident_id: int
    context: str
    planning: PlanningInput


def prepare_incident_plan(
    session: Session,
    incident: Incident,
    answer: str,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
) -> IncidentPlanning:
    """Une seule réponse par imprévu (vérifiée, enregistrée), puis la demande de plan."""
    if incident.status is IncidentStatus.REPORTED:
        raise IncidentError("incident.error.not_read")
    if incident.status is IncidentStatus.PLANNED:
        raise IncidentError("incident.error.done")
    answer = check_text(session, answer, required=bool(incident.questions))
    incident.answer = answer or None
    incident.status = IncidentStatus.PLANNED
    session.flush()
    record_event(
        session,
        kind="incident.answered",
        entity="incident",
        entity_id=incident.id,
        actor=actor,
        payload={"answer": incident.answer},
    )
    return IncidentPlanning(
        incident_id=incident.id,
        context=planning_context(incident),
        planning=prepare_planning(session, at=at, min_batches=min_batches, actor=actor),
    )


def report_described_incident(session: Session, text: str, *, at: datetime, actor: str) -> Incident:
    """Imprévu déjà précisé dans le chat et relu par la propriétaire : rien à reformuler."""
    incident = report_incident(session, text, at=at, day_incomplete=False, actor=actor)
    incident.reformulation = incident.text
    incident.status = IncidentStatus.READ
    session.flush()
    return incident


def plannable_incident(session: Session, incident_id: int) -> Incident:
    """Imprévu dont un plan peut tenir compte : lu, questions répondues, toujours sans prénom."""
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise IncidentError("incident.error.unknown")
    if incident.status is IncidentStatus.REPORTED:
        raise IncidentError("incident.error.not_read")
    if incident.status is IncidentStatus.READ and incident.questions:
        raise IncidentError("incident.error.unanswered")
    if contains_worker_name(session, planning_context(incident)):
        raise NameInTextError()
    return incident


def prepare_known_incident_plan(
    session: Session, incident_id: int, *, at: datetime, min_batches: int, actor: str
) -> IncidentPlanning:
    """Premier plan pour un imprévu du chat, ou nouvel essai : la réponse n'est pas redemandée."""
    incident = plannable_incident(session, incident_id)
    if incident.status is IncidentStatus.READ:
        return prepare_incident_plan(
            session, incident, "", at=at, min_batches=min_batches, actor=actor
        )
    return IncidentPlanning(
        incident_id=incident.id,
        context=planning_context(incident),
        planning=prepare_planning(session, at=at, min_batches=min_batches, actor=actor),
    )


def record_incident_plan(
    session: Session,
    request: IncidentPlanning,
    result: AgentResult,
    *,
    model: str,
    max_steps: int,
    actor: str,
) -> Decision:
    decision = record_decision(
        session,
        request.planning,
        result,
        model=model,
        max_steps=max_steps,
        actor=actor,
        extra={"incident_id": request.incident_id, "context": request.context},
    )
    incident = session.get(Incident, request.incident_id)
    if incident is not None:
        incident.plan_event_id = decision.event_id
        session.flush()
    return decision


def answer_and_plan(
    session: Session,
    client: AgentClient,
    incident: Incident,
    answer: str,
    *,
    at: datetime,
    model: str,
    max_steps: int,
    min_batches: int,
    actor: str,
) -> Decision:
    """Raccourci (tests, scripts) : réponse, demande de plan et trace dans la même session."""
    request = prepare_incident_plan(
        session, incident, answer, at=at, min_batches=min_batches, actor=actor
    )
    result = ask_agent(
        client, request.planning, model=model, max_steps=max_steps, context=request.context
    )
    return record_incident_plan(
        session, request, result, model=model, max_steps=max_steps, actor=actor
    )
