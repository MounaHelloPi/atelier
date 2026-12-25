"""Panne d'une machine (tâches 8.19 et 8.24, ADR 0056 et 0060).

Celle qui l'a dans le plan suivi perd ce travail : son lot en cours et ses lots en pause sur cette
opération redeviennent à faire, et ses cartes de ce travail sortent du plan. Rien n'est redonné
tout seul : la propriétaire revoit le plan. Le temps déjà travaillé reste, l'habitude aussi.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.board import without_task
from atelier.machines import machines, set_down
from atelier.models import Card, CardStatus, Event, Machine, PunchKind, Worker
from atelier.planning.service import current_plan, machine_user, release_cards
from atelier.punching import current_card, punch, started_by
from atelier.states import transition_card


@dataclass(frozen=True)
class Freed:
    """Ce que la panne a changé, pour le dire et pour le défaire."""

    worker_code: str
    punch_id: int | None  # arrêt du lot en cours
    card_id: int | None  # ce lot
    paused_ids: tuple[int, ...]  # lots en pause redevenus à faire
    released_ids: tuple[int, ...]  # cartes sorties du plan suivi


def break_down(
    session: Session,
    machine: Machine,
    *,
    at: datetime,
    actor: str,
    min_batches: int,
    locale: str = "fr",
) -> Freed | None:
    """Note la panne ; None : déjà en panne, ou personne n'y travaille."""
    if machine.down_since is not None:
        return None
    worker = machine_user(session, current_plan(session), machine)
    set_down(session, machine, at=at, actor=actor, user=worker)
    if worker is None:
        # Un plan à valider peut quand même compter dessus.
        release_cards(session, machine, at=at, min_batches=min_batches, actor=actor, locale=locale)
        return None
    running = current_card(session, worker)
    stop = None
    # Un travail d'une autre opération ne dépend pas de cette machine.
    if running is not None and _uses(running, machine):
        stop = punch(
            session, worker.code, PunchKind.CARD_STOP, at=at, card_id=running.id, actor=actor
        )
    paused = [
        card
        for card in session.query(Card).filter_by(status=CardStatus.PAUSED).order_by(Card.id)
        if _uses(card, machine) and started_by(session, card) == worker.id
    ]
    for card in paused:
        transition_card(session, card, CardStatus.TODO, actor=actor)
    released = release_cards(
        session, machine, at=at, min_batches=min_batches, actor=actor, locale=locale
    )
    return Freed(
        worker_code=worker.code,
        punch_id=stop.id if stop else None,
        card_id=stop.card_id if stop else None,
        paused_ids=tuple(card.id for card in paused),
        released_ids=tuple(released),
    )


def stranded(session: Session, at: datetime) -> list[Worker]:
    """Ouvrières sans tâche depuis la panne de leur machine, tant que cette machine est en panne :
    lue au journal. Celle qui a simplement fini son travail n'y est pas."""
    codes = set()
    for machine in machines(session):
        if machine.down_since is None:
            continue
        journal = session.query(Event).filter_by(
            kind="machine.down", entity="machine", entity_id=machine.id
        )
        last = journal.order_by(Event.id.desc()).first()
        if last is not None and "worker" in (last.payload or {}):
            codes.add(last.payload["worker"])
    return [w for w in without_task(session, at) if w.code in codes]


def _uses(card: Card, machine: Machine) -> bool:
    """Même travail ; une carte sans opération est une coupe."""
    return card.operation_id == machine.operation_id
