"""Les lots rangés sous leur commande (tâche 8.2) : où en est chacun, en lecture seule.

La commande regroupe ses lots. Un lot avance d'opération en opération ; tant que la coupe n'est
pas notée, la variante forme une seule ligne. Aucune ouvrière n'est nommée ici (ADR 0024).
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.blockages import Stops, cause_of, current_stops
from atelier.models import (
    CLOSED_ORDERS,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    OrderStatus,
    ProductionOrder,
)
from atelier.shipments import good_pieces


class Stage(StrEnum):
    DONE = "done"
    NOW = "now"
    LATER = "later"


class LotState(StrEnum):
    TODO = "todo"
    RUNNING = "running"
    PAUSED = "paused"
    BLOCKED = "blocked"
    TO_SPLIT = "to_split"  # coupe finie, lots à préparer
    READY = "ready"


@dataclass(frozen=True)
class Lot:
    variant_id: int | None
    sku: str
    number: int | None  # None : pas encore de lot (coupe), ou retouche
    kind: CardKind
    pieces: int
    stages: tuple[Stage, ...]
    state: LotState
    operation: str | None  # prochaine opération ; None pour la coupe et la retouche
    cause: BlockageCause | None = None
    card_id: int | None = None  # carte du moment ; None : plus rien à faire


@dataclass(frozen=True)
class OrderWork:
    id: int
    article: str
    due_date: date
    urgent: bool
    ready: int
    total: int
    lots: tuple[Lot, ...]
    suspended: bool = False

    @property
    def percent(self) -> int:
        return min(100, self.ready * 100 // self.total) if self.total else 0

    def keep(self, wanted: Callable[[Lot], bool]) -> "OrderWork":
        """La commande avec ses seuls lots encore à faire et voulus."""
        lots = (lot for lot in self.lots if lot.card_id is not None and wanted(lot))
        return replace(self, lots=tuple(lots))


_RUNNING = {
    CardStatus.TODO: LotState.TODO,
    CardStatus.IN_PROGRESS: LotState.RUNNING,
    CardStatus.PAUSED: LotState.PAUSED,
}


def _lot(cards: list[Card], later: int, stops: Stops) -> Lot:
    """`cards` : les cartes du lot, dans l'ordre des opérations ; `later` : opérations à venir
    qui n'ont pas encore de carte (la coupe n'est pas notée)."""
    first = cards[0]
    current = next((c for c in cards if c.status is not CardStatus.DONE), None)
    cause = cause_of(stops, current) if current is not None else None
    if current is None:
        to_split = first.kind is CardKind.CUTTING and first.cut_quantity is None
        state = LotState.TO_SPLIT if to_split else LotState.READY
    elif cause is not None:
        state = LotState.BLOCKED
    else:
        state = _RUNNING[current.status]
    stages = [Stage.DONE] if first.kind is CardKind.BATCH else []  # la coupe est déjà faite
    for card in cards:
        if card.status is CardStatus.DONE:
            stages.append(Stage.DONE)
        else:
            stages.append(Stage.NOW if card is current else Stage.LATER)
    operation = current.operation if current is not None else None
    return Lot(
        variant_id=first.variant_id,
        sku=first.variant.sku if first.variant is not None else "",
        number=first.batch_number,
        kind=first.kind,
        pieces=first.quantity,
        stages=(*stages, *[Stage.LATER] * later),
        state=state,
        operation=operation.name if operation is not None else None,
        cause=cause,
        card_id=current.id if current is not None else None,
    )


def _lots(order: ProductionOrder, cards: Iterable[Card], stops: Stops) -> list[Lot]:
    position = {step.operation_id: step.position for step in order.steps}
    cuts: list[Card] = []
    reworks: list[Card] = []
    batches: dict[tuple[int | None, int | None], list[Card]] = defaultdict(list)
    for card in cards:
        if card.kind is CardKind.CUTTING:
            cuts.append(card)
        elif card.kind is CardKind.REWORK:
            reworks.append(card)
        else:
            batches[(card.variant_id, card.batch_number)].append(card)
    lots = [_lot([c], len(position), stops) for c in cuts if c.cut_quantity is None]
    for group in batches.values():
        group.sort(key=lambda c: position.get(c.operation_id or 0, 0))
        lots.append(_lot(group, 0, stops))
    return lots + [_lot([c], 0, stops) for c in reworks]


def orders_with_lots(session: Session) -> list[OrderWork]:
    """Commandes lancées, ni terminées ni annulées, urgentes d'abord, puis par échéance."""
    orders = session.scalars(
        select(ProductionOrder)
        .where(ProductionOrder.status.not_in([OrderStatus.DRAFT, *CLOSED_ORDERS]))
        .order_by(ProductionOrder.urgent.desc(), ProductionOrder.due_date, ProductionOrder.id)
    ).all()
    cards: dict[int, list[Card]] = defaultdict(list)
    for card in session.scalars(
        select(Card)
        .where(Card.order_id.in_([o.id for o in orders]))
        .order_by(Card.variant_id, Card.batch_number, Card.id)
    ):
        cards[card.order_id].append(card)
    stops = current_stops(session)
    return [
        OrderWork(
            id=order.id,
            article=order.article.name,
            due_date=order.due_date,
            urgent=order.urgent,
            ready=sum(good_pieces(session, order).values()),
            total=sum(line.quantity for line in order.lines),
            lots=tuple(_lots(order, cards[order.id], stops)),
            suspended=order.suspended_at is not None,
        )
        for order in orders
    ]
