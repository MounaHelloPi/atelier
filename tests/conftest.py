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


@pytest.fixture(autouse=True)
def no_real_model_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Variable vide : l'atelier ne cherche pas la clé du compte Windows (ADR 0033). Les tests
    n'appellent jamais le vrai modèle."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")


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
