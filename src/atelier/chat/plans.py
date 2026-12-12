"""Plan demandé depuis le chat (tâche 3.5) : même agent, même vérification et même trace que
l'écran Plan. Un plan accepté devient une carte à valider ; un plan refusé n'est jamais affiché,
seules ses raisons le sont.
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
from atelier.planning.service import Decision, PlanningInput, prepare_planning, record_decision


@dataclass(frozen=True)
class PlanJob:
    """Ce qui part vers l'agent, lu avant l'appel au modèle."""

    planning: PlanningInput
    incident: IncidentPlanning | None

    @property
    def context(self) -> str | None:
        return self.incident.context if self.incident else None


def prepare_job(
    session: Session, incident_id: int | None, *, at: datetime, min_batches: int, actor: str
) -> PlanJob:
    if incident_id is None:
        planning = prepare_planning(session, at=at, min_batches=min_batches, actor=actor)
        return PlanJob(planning=planning, incident=None)
    incident = prepare_known_incident_plan(
        session, incident_id, at=at, min_batches=min_batches, actor=actor
    )
    return PlanJob(planning=incident.planning, incident=incident)


def record_job(
    session: Session, job: PlanJob, result: AgentResult, *, model: str, max_steps: int, actor: str
) -> Decision:
    if job.incident is not None:
        return record_incident_plan(
            session, job.incident, result, model=model, max_steps=max_steps, actor=actor
        )
    return record_decision(
        session, job.planning, result, model=model, max_steps=max_steps, actor=actor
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
