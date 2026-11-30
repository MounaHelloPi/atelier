from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy.orm import Session

from atelier.db import create_all, make_engine, make_session_factory
from atelier.models import (
    Article,
    Card,
    CardKind,
    Operation,
    OrderLine,
    ProductionOrder,
    Variant,
)


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine("sqlite://")
    create_all(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


@pytest.fixture
def order(session: Session) -> ProductionOrder:
    article = Article(name="Pantalon test")
    variant = Variant(article=article, sku="PANT-TEST-M")
    o = ProductionOrder(article=article, due_date=date(2027, 1, 10))
    o.lines.append(OrderLine(variant=variant, quantity=20))
    session.add(o)
    session.flush()
    return o


@pytest.fixture
def card(session: Session, order: ProductionOrder) -> Card:
    op = Operation(code="ASM", name="Assemblage")
    c = Card(order=order, kind=CardKind.BATCH, operation=op, quantity=10)
    session.add(c)
    session.flush()
    return c
