"""Panne d'une machine (tâche 8.19, ADR 0056).

L'ouvrière placée dessus n'a plus de tâche : elle quitte la machine, son lot en cours et ses lots
en pause sur ce travail redeviennent à faire, et ses cartes sortent du plan. Rien n'est redonné
tout seul : la propriétaire la place ailleurs ou revoit le plan. Le temps déjà travaillé reste.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.board import without_task
from atelier.machines import free_machine, machine_of, machines, set_down
from atelier.models import Card, CardStatus, Event, Machine, PunchKind, Worker
from atelier.planning.service import release_cards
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
    """Note la panne ; None : déjà en panne, ou personne n'y était placé."""
    if machine.down_since is not None:
        return None
    set_down(session, machine, at=at, actor=actor)
    worker = machine.worker
    if worker is None:
        return None
    free_machine(session, machine, actor=actor)
    running = current_card(session, worker)
    stop = None
    # Un travail commencé avant d'être placée ici ne dépend pas de cette machine.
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
        session, worker, at=at, min_batches=min_batches, actor=actor, locale=locale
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
    lues au journal. Celle qui a simplement fini son travail n'y est pas."""
    codes = set()
    for machine in machines(session):
        if machine.down_since is None:
            continue
        journal = session.query(Event).filter_by(entity="machine", entity_id=machine.id)
        last = journal.order_by(Event.id.desc()).limit(2).all()
        if [e.kind for e in last] == ["machine.freed", "machine.down"]:
            codes.add(last[0].payload["worker"])
    return [
        w for w in without_task(session, at) if w.code in codes and machine_of(session, w) is None
    ]


def _uses(card: Card, machine: Machine) -> bool:
    """Même travail ; une carte sans opération est une coupe."""
    return card.operation_id == machine.operation_id
