"""Tableau « À faire » (tâche 4.6) : à décider, en cours, fait aujourd'hui. Lecture seule.

Rien n'est enregistré ici : les colonnes se lisent dans l'état des ordres et des cartes. Le
travail est regroupé par ordre et par opération, jamais par ouvrière (ADR 0024).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.clock import from_local, workshop_day
from atelier.home import Decision, build_decisions
from atelier.models import (
    Card,
    CardStatus,
    ProductionOrder,
    Punch,
    PunchKind,
    Shipment,
    ShipmentStatus,
)
from atelier.punching import valid_punches


@dataclass(frozen=True)
class Work:
    order_id: int
    article: str
    operation: str | None  # None pour la coupe
    pieces: int


@dataclass(frozen=True)
class Sent:
    order_id: int
    article: str
    pieces: int


@dataclass(frozen=True)
class Todo:
    decisions: list[Decision]
    running: list[Work]
    finished: list[Work]
    sent: list[Sent]


def _grouped(cards: Iterable[Card]) -> list[Work]:
    pieces: dict[tuple[int, str | None], int] = {}
    orders: dict[int, ProductionOrder] = {}
    for card in cards:
        key = (card.order_id, card.operation.name if card.operation else None)
        pieces[key] = pieces.get(key, 0) + card.quantity
        orders[card.order_id] = card.order
    return [
        Work(order_id, orders[order_id].article.name, operation, total)
        for (order_id, operation), total in pieces.items()
    ]


def build_todo(session: Session, at: datetime) -> Todo:
    day = workshop_day(at)
    start = from_local(datetime.combine(day, time()))
    end = from_local(datetime.combine(day + timedelta(days=1), time()))
    begun = select(Card).where(Card.status.in_([CardStatus.IN_PROGRESS, CardStatus.PAUSED]))
    ended_today = (
        valid_punches(session)
        .filter(Punch.kind == PunchKind.CARD_END, Punch.at >= start, Punch.at < end)
        .with_entities(Punch.card_id)
    )
    done = select(Card).where(
        Card.status == CardStatus.DONE, Card.id.in_([card_id for (card_id,) in ended_today])
    )
    shipments = select(Shipment).where(
        Shipment.status == ShipmentStatus.SENT, Shipment.sent_at >= start, Shipment.sent_at < end
    )
    return Todo(
        decisions=build_decisions(session),
        running=_grouped(session.scalars(begun.order_by(Card.order_id, Card.id))),
        finished=_grouped(session.scalars(done.order_by(Card.order_id, Card.id))),
        sent=[
            Sent(s.order_id, s.order.article.name, sum(line.quantity for line in s.lines))
            for s in session.scalars(shipments.order_by(Shipment.id))
        ],
    )
