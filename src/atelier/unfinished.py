"""Lots commencés un autre jour et pas finis, signalés à la propriétaire (ADR 0070).

Deux cas : le lot est en pause depuis le départ de l'ouvrière, et le plan le reprend ; ou il est
resté « en cours » parce que le départ n'a pas été pointé, et la propriétaire corrige le pointage.
Lecture seule.
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.blockages import cause_of, current_stops
from atelier.clock import workshop_day
from atelier.models import CLOSED_ORDERS, Card, CardStatus, ProductionOrder, Punch, Worker
from atelier.punching import started_by, valid_punches


@dataclass(frozen=True)
class MissingDeparture:
    card: Card
    worker_id: int
    day: date  # jour du départ oublié


def _left_open(session: Session, status: CardStatus, at: datetime) -> list[tuple[Card, date]]:
    """Cartes dans cet état dont le dernier pointage date d'un autre jour, avec ce jour."""
    cards = session.scalars(
        select(Card)
        .join(ProductionOrder, Card.order_id == ProductionOrder.id)
        .where(Card.status == status, ProductionOrder.status.not_in(CLOSED_ORDERS))
        .order_by(Card.id)
    )
    found = []
    for card in cards:
        last = (
            valid_punches(session)
            .filter(Punch.card_id == card.id)
            .order_by(Punch.at.desc(), Punch.id.desc())
            .first()
        )
        if last is not None and workshop_day(last.at) < workshop_day(at):
            found.append((card, workshop_day(last.at)))
    return found


def missing_departures(session: Session, at: datetime) -> list[MissingDeparture]:
    found = []
    for card, day in _left_open(session, CardStatus.IN_PROGRESS, at):
        holder = started_by(session, card)
        worker = session.get(Worker, holder) if holder is not None else None
        if worker is not None and worker.active:
            found.append(MissingDeparture(card, worker.id, day))
    return found


def unfinished_lots(session: Session, at: datetime) -> int:
    """Nombre de lots en pause depuis un autre jour ; un lot bloqué est déjà signalé ailleurs."""
    stops = current_stops(session)
    paused = _left_open(session, CardStatus.PAUSED, at)
    return sum(cause_of(stops, card) is None for card, _ in paused)
