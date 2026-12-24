"""Plan demandé depuis le chat (tâche 3.5) : construit par le code, comme à l'écran Plan.

Un plan accepté devient une carte à valider ; un plan refusé n'est jamais affiché, seules ses
raisons le sont.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from atelier.chat.service import add_card
from atelier.chat.tools import PlanDraft
from atelier.i18n import translate
from atelier.models import ChatAuthor, ChatMessage
from atelier.planning.service import Decision, plan_by_code


def plan_without_agent(
    session: Session, *, at: datetime, min_batches: int, actor: str, locale: str
) -> None:
    """Le code construit le plan (ADR 0038) : aucun second appel au modèle."""
    decision = plan_by_code(session, at=at, min_batches=min_batches, actor=actor, locale=locale)
    post_decision(session, decision, at=at, locale=locale)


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
