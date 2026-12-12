"""Plan demandé automatiquement après une sortie sans retour (tâche 2.2, ADR 0021).

Une ouvrière sortie depuis `minutes` minutes (30 par défaut) sans retour : l'agent reçoit une
demande de plan, comme si la propriétaire avait cliqué « Replanifier ». Le plan reste proposé,
à valider par elle. Une demande au plus par sortie (notée dans le journal, même si l'agent ne
répond pas ou si le plan est refusé) ; aucune demande tant qu'un plan attend sa validation.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Event, Punch, Worker
from atelier.planning.agent import AgentClient, AgentResult
from atelier.planning.service import (
    Decision,
    ask_agent,
    pending_plan,
    prepare_planning,
    record_decision,
)
from atelier.punching import exit_in_progress

AUTO_ACTOR = "system"


def overdue_exits(session: Session, at: datetime, minutes: int) -> list[Punch]:
    """Sorties du jour sans retour depuis au moins `minutes` minutes."""
    limit = timedelta(minutes=minutes)
    exits = []
    for worker in session.query(Worker).filter_by(active=True).order_by(Worker.id):
        out = exit_in_progress(session, worker, at)
        if out is not None and at - out.at >= limit:
            exits.append(out)
    return exits


def _already_requested(session: Session, exit_punch: Punch) -> bool:
    return (
        session.query(Event)
        .filter_by(kind="plan.auto_requested", entity="punch", entity_id=exit_punch.id)
        .first()
        is not None
    )


def replan_after_exits(
    factory: Callable[[], Session],
    agent_client: Callable[[], AgentClient],
    *,
    at: datetime,
    minutes: int,
    model: str,
    max_steps: int,
    min_batches: int,
) -> Decision | None:
    """Demande un plan si une sortie dépasse le délai ; None si rien n'est demandé."""
    with factory() as session:
        exits = [
            p for p in overdue_exits(session, at, minutes) if not _already_requested(session, p)
        ]
        if not exits or pending_plan(session) is not None:
            return None
        for exit_punch in exits:
            # Le journal porte l'identifiant du pointage, jamais de motif ni de prénom.
            record_event(
                session,
                kind="plan.auto_requested",
                entity="punch",
                entity_id=exit_punch.id,
                actor=AUTO_ACTOR,
                payload={"minutes": minutes},
            )
        planning = prepare_planning(session, at=at, min_batches=min_batches, actor=AUTO_ACTOR)
        session.commit()
    # Appel au modèle hors transaction, comme pour la demande de la propriétaire.
    try:
        client = agent_client()
    except Exception:  # client impossible à créer (pas de clé) : tracé comme « ne répond pas »
        result = AgentResult(proposal=None, error="unavailable", steps=0)
    else:
        result = ask_agent(client, planning, model=model, max_steps=max_steps)
    with factory() as session:
        try:
            decision = record_decision(
                session, planning, result, model=model, max_steps=max_steps, actor=AUTO_ACTOR
            )
            session.commit()
        except IntegrityError:  # la propriétaire a demandé un plan au même moment
            session.rollback()
            return None
    return decision
