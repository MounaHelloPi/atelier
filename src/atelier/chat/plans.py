"""Plan demandé depuis le chat (tâche 3.5) : construit par le code, comme à l'écran Plan.

Un plan accepté devient une carte à valider ; un plan refusé n'est jamais affiché, seules ses
raisons le sont. Un plan refusé en texte libre est refait de la même façon (ADR 0055).
"""

from datetime import datetime

from sqlalchemy.orm import Session

from atelier.chat.service import add_card
from atelier.chat.tools import PlanDraft, PlanRefusal
from atelier.i18n import translate
from atelier.models import ChatAuthor, ChatMessage, Plan
from atelier.names import worker_names
from atelier.planning.service import (
    Decision,
    already_refused,
    pending_plan,
    plan_by_code,
    refuse_and_replan,
    wishes_of,
)
from atelier.planning.wishes import why_same, wish_lines


def plan_without_agent(
    session: Session, *, at: datetime, min_batches: int, actor: str, locale: str
) -> None:
    """Le code construit le plan (ADR 0038) : aucun second appel au modèle."""
    decision = plan_by_code(session, at=at, min_batches=min_batches, actor=actor, locale=locale)
    post_decision(session, decision, at=at, locale=locale)


def refuse_without_agent(
    session: Session,
    refusal: PlanRefusal,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str,
) -> None:
    """Comme l'écran « Refuser ce plan ». L'atelier a pu bouger pendant la réponse de l'agent :
    rien n'est alors refusé, et la conversation le dit."""
    plan = pending_plan(session)
    if plan is None or plan.id != refusal.plan_id:
        _post(session, translate(locale, "chat.card.error.no_plan"), at=at)
        return
    try:
        decision = refuse_and_replan(
            session,
            plan,
            refusal.wish,
            at=at,
            min_batches=min_batches,
            actor=actor,
            locale=locale,
        )
    except ValueError:  # levée avant toute écriture
        _post(session, translate(locale, "chat.refusal.error.moved"), at=at)
        return
    post_decision(session, decision, at=at, locale=locale)


def _presentation(session: Session, plan: Plan, locale: str) -> str:
    """Ce que le plan suit, ou pourquoi il n'a pas changé (ADR 0050)."""
    named = worker_names(session).__getitem__
    wishes = wishes_of(session, plan)
    if already_refused(session, plan):
        return f"{translate(locale, 'plan.same')} {why_same(wishes, named, locale)}"
    ready = translate(locale, "chat.plan.ready")
    if lines := wish_lines(wishes, named, locale):
        return f"{ready} {translate(locale, 'plan.wishes', wishes=', '.join(lines))}"
    return ready


def post_decision(session: Session, decision: Decision, *, at: datetime, locale: str) -> None:
    """Résultat dit dans la conversation, par le code : aucun appel de plus au modèle."""
    if decision.error is not None:
        post_error(session, decision.error, at=at, locale=locale)
        return
    if decision.plan is None:
        names = worker_names(session)
        reasons = [
            translate(
                locale,
                f"plan.violation.{v.code}",
                card=v.card_id,
                worker=names.get(v.worker_code or "", v.worker_code),
            )
            for v in decision.violations
        ]
        _post(session, "\n".join([translate(locale, "plan.refused"), *reasons]), at=at)
        return
    message = _post(session, _presentation(session, decision.plan, locale), at=at)
    add_card(session, message, PlanDraft(plan_id=decision.plan.id), at=at)


def post_error(session: Session, error: str, *, at: datetime, locale: str) -> None:
    cause = translate(locale, f"plan.error.{error}")
    _post(session, f"{cause} {translate(locale, 'chat.plan.no_plan')}", at=at)


def _post(session: Session, text: str, *, at: datetime) -> ChatMessage:
    message = ChatMessage(at=at, author=ChatAuthor.AGENT, text=text)
    session.add(message)
    session.flush()
    return message
