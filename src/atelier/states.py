"""Transitions d'état des ordres et des cartes (ADR 0016)."""

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Card, CardStatus, OrderStatus, ProductionOrder

ORDER_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.DRAFT: frozenset({OrderStatus.LAUNCHED, OrderStatus.CANCELLED}),
    OrderStatus.LAUNCHED: frozenset({OrderStatus.CUTTING, OrderStatus.CANCELLED}),
    OrderStatus.CUTTING: frozenset({OrderStatus.IN_PRODUCTION, OrderStatus.CANCELLED}),
    OrderStatus.IN_PRODUCTION: frozenset(
        {OrderStatus.PARTIALLY_DELIVERED, OrderStatus.DONE, OrderStatus.CANCELLED}
    ),
    OrderStatus.PARTIALLY_DELIVERED: frozenset({OrderStatus.DONE, OrderStatus.CANCELLED}),
    OrderStatus.DONE: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}

CARD_TRANSITIONS: dict[CardStatus, frozenset[CardStatus]] = {
    CardStatus.TODO: frozenset({CardStatus.IN_PROGRESS, CardStatus.PAUSED}),
    CardStatus.IN_PROGRESS: frozenset({CardStatus.PAUSED, CardStatus.DONE}),
    CardStatus.PAUSED: frozenset({CardStatus.TODO, CardStatus.IN_PROGRESS}),
    CardStatus.DONE: frozenset(),
}


class InvalidTransitionError(ValueError):
    pass


def transition_order(
    session: Session, order: ProductionOrder, to: OrderStatus, *, actor: str
) -> None:
    src = order.status
    if to not in ORDER_TRANSITIONS[src]:
        raise InvalidTransitionError(f"order {src} -> {to}")
    order.status = to
    session.flush()
    record_event(
        session,
        kind="order.status_changed",
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload={"from": src.value, "to": to.value},
    )


def transition_card(session: Session, card: Card, to: CardStatus, *, actor: str) -> None:
    src = card.status
    if to not in CARD_TRANSITIONS[src]:
        raise InvalidTransitionError(f"card {src} -> {to}")
    card.status = to
    session.flush()
    record_event(
        session,
        kind="card.status_changed",
        entity="card",
        entity_id=card.id,
        actor=actor,
        payload={"from": src.value, "to": to.value},
    )
