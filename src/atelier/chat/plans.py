"""Plan demandé depuis le chat (tâche 3.5) : construit par le code, comme à l'écran Plan. Lié à
un imprévu en texte libre, il est encore demandé à l'agent (ADR 0038, jusqu'à la tâche 7.5).

Un plan accepté devient une carte à valider ; un plan refusé n'est jamais affiché, seules ses
raisons le sont.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.chat.service import add_card
from atelier.chat.tools import PlanDraft
from atelier.i18n import translate
from atelier.models import ChatAuthor, ChatMessage
from atelier.planning.agent import AgentResult
from atelier.planning.incidents import (
    IncidentPlanning,
    prepare_known_incident_plan,
    record_incident_plan,
)
from atelier.planning.service import Decision, PlanningInput, plan_by_code


@dataclass(frozen=True)
class PlanJob:
    """Ce qui part vers l'agent, lu avant l'appel au modèle."""

    incident: IncidentPlanning

    @property
    def planning(self) -> PlanningInput:
        return self.incident.planning

    @property
    def context(self) -> str:
        return self.incident.context


def prepare_job(
    session: Session, incident_id: int, *, at: datetime, min_batches: int, actor: str
) -> PlanJob:
    incident = prepare_known_incident_plan(
        session, incident_id, at=at, min_batches=min_batches, actor=actor
    )
    return PlanJob(incident=incident)


def plan_without_agent(
    session: Session, *, at: datetime, min_batches: int, actor: str, locale: str
) -> None:
    """Plan demandé sans imprévu : le code le construit (ADR 0038), aucun second appel."""
    decision = plan_by_code(session, at=at, min_batches=min_batches, actor=actor, locale=locale)
    post_decision(session, decision, at=at, locale=locale)


def record_job(
    session: Session, job: PlanJob, result: AgentResult, *, model: str, max_steps: int, actor: str
) -> Decision:
    return record_incident_plan(
        session, job.incident, result, model=model, max_steps=max_steps, actor=actor
    )


def post_decision(session: Session, decision: Decision, *, at: datetime, locale: str) -> None:
    """Résultat dit dans la conversation, par le code : aucun appel de plus au modèle."""
    if decision.error is not None:
        post_error(session, decision.error, at=at, locale=locale)
        return
    if decision.plan is None:
        reasons = [
            translate(locale, f"plan.violation.{v.code}", card=v.card_id, worker=v.worker_code)
            for v in decision.violations
        ]
        _post(session, "\n".join([translate(locale, "plan.refused"), *reasons]), at=at)
        return
    message = _post(session, translate(locale, "chat.plan.ready"), at=at)
    add_card(session, message, PlanDraft(plan_id=decision.plan.id), at=at)


def post_error(session: Session, error: str, *, at: datetime, locale: str) -> None:
    cause = translate(locale, f"plan.error.{error}")
    _post(session, f"{cause} {translate(locale, 'chat.plan.no_plan')}", at=at)


def _post(session: Session, text: str, *, at: datetime) -> ChatMessage:
    message = ChatMessage(at=at, author=ChatAuthor.AGENT, text=text)
    session.add(message)
    session.flush()
    return message
