import itertools

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.models import Card, CardStatus, Event, OrderStatus, ProductionOrder
from atelier.states import (
    CARD_TRANSITIONS,
    ORDER_TRANSITIONS,
    InvalidTransitionError,
    transition_card,
    transition_order,
)

ORDER_FORBIDDEN = [
    (a, b) for a, b in itertools.product(OrderStatus, OrderStatus) if b not in ORDER_TRANSITIONS[a]
]
CARD_FORBIDDEN = [
    (a, b) for a, b in itertools.product(CardStatus, CardStatus) if b not in CARD_TRANSITIONS[a]
]


def test_order_happy_path_writes_one_event_per_transition(
    session: Session, order: ProductionOrder
) -> None:
    path = [
        OrderStatus.LAUNCHED,
        OrderStatus.CUTTING,
        OrderStatus.IN_PRODUCTION,
        OrderStatus.PARTIALLY_DELIVERED,
        OrderStatus.DONE,
    ]
    for status in path:
        transition_order(session, order, status, actor="owner")
    assert order.status is OrderStatus.DONE
    events = session.scalars(select(Event).where(Event.entity == "order")).all()
    assert [e.payload["to"] for e in events] == [s.value for s in path]
    assert all(e.actor == "owner" for e in events)


@pytest.mark.parametrize(("src", "dst"), ORDER_FORBIDDEN, ids=str)
def test_forbidden_order_transition_is_refused(
    session: Session, order: ProductionOrder, src: OrderStatus, dst: OrderStatus
) -> None:
    order.status = src
    before = session.scalars(select(Event)).all()
    with pytest.raises(InvalidTransitionError):
        transition_order(session, order, dst, actor="owner")
    assert order.status is src
    assert session.scalars(select(Event)).all() == before


@pytest.mark.parametrize(("src", "dst"), CARD_FORBIDDEN, ids=str)
def test_forbidden_card_transition_is_refused(
    session: Session, card: Card, src: CardStatus, dst: CardStatus
) -> None:
    card.status = src
    with pytest.raises(InvalidTransitionError):
        transition_card(session, card, dst, actor="W001")
    assert card.status is src


def test_card_pause_and_resume(session: Session, card: Card) -> None:
    for status in (CardStatus.IN_PROGRESS, CardStatus.PAUSED, CardStatus.IN_PROGRESS):
        transition_card(session, card, status, actor="owner")
    transition_card(session, card, CardStatus.DONE, actor="W001")
    assert card.status is CardStatus.DONE
    assert len(session.scalars(select(Event).where(Event.entity == "card")).all()) == 4
