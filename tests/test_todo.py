"""« À faire » (tâches 4.6 et 8.2) : décisions, lots sous leur commande, aucune ouvrière nommée."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.blockages import open_blockage
from atelier.cutting import cutting_cards, record_cut
from atelier.db import create_all
from atelier.home import build_home
from atelier.i18n import translate
from atelier.lots import LotState, Stage, orders_with_lots
from atelier.main import create_app
from atelier.models import (
    Article,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Operation,
    ProductionOrder,
    PunchKind,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning.service import set_skills
from atelier.punching import create_worker, punch
from atelier.shipments import send_shipment, validate_shipment
from atelier.shop import FakeShop
from atelier.todo import Sent, Work, build_todo
from tests.database import database_url
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)
NOW = T0 + timedelta(hours=2)


def _running_order(session: Session) -> ProductionOrder:
    """Coupe finie, premier lot fini, deuxième lot en cours."""
    asm = Operation(code="ASM", name="Assemblage")
    article = Article(name="Hoodie")
    session.add_all([asm, article])
    session.flush()
    step = StepInput(operation_id=asm.id, estimated_seconds_per_piece=60)
    save_tech_sheet(session, article, instructions="", steps=[step], actor="owner")
    worker = create_worker(session, "A1", "Amel", actor="owner")
    set_skills(session, worker, {asm.id}, can_cut=True, actor="owner")
    shop = FakeShop({"H-S": "active"})
    order = create_order(session, shop, article, {"H-S": 20}, date(2027, 1, 10), actor="owner")
    launch_order(session, order, actor="owner")
    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    (cut,) = cutting_cards(session, order)
    _start(session, cut, 1)
    _end(session, cut, 5)
    record_cut(session, cut, 20, default_batch_size=10, actor="owner")
    first, second = session.query(Card).filter_by(kind=CardKind.BATCH).order_by(Card.id)
    _start(session, first, 10)
    _end(session, first, 20)
    _start(session, second, 30)
    return order


def _start(session: Session, card: Card, minute: int) -> None:
    at = T0 + timedelta(minutes=minute)
    punch(session, "A1", PunchKind.CARD_START, at=at, card_id=card.id)


def _end(session: Session, card: Card, minute: int) -> None:
    at = T0 + timedelta(minutes=minute)
    punch(session, "A1", PunchKind.CARD_END, at=at, card_id=card.id)


def test_empty_workshop(session: Session) -> None:
    todo = build_todo(session, NOW)
    assert (todo.decisions, todo.orders, todo.finished, todo.sent) == ([], [], [], [])


def test_columns_follow_the_work(session: Session) -> None:
    order = _running_order(session)
    todo = build_todo(session, NOW)
    assert todo.decisions == build_home(session, NOW).decisions
    assert [d.kind for d in todo.decisions] == ["ship"]
    (work,) = todo.orders
    assert (work.id, work.article, work.ready, work.total) == (order.id, "Hoodie", 10, 20)
    assert [(lot.number, lot.pieces, lot.state, lot.operation) for lot in work.lots] == [
        (1, 10, LotState.READY, None),
        (2, 10, LotState.RUNNING, "Assemblage"),
    ]
    assert [lot.stages for lot in work.lots] == [
        (Stage.DONE, Stage.DONE),
        (Stage.DONE, Stage.NOW),
    ]
    assert todo.finished == [
        Work(order.id, "Hoodie", None, 20),
        Work(order.id, "Hoodie", "Assemblage", 10),
    ]


def test_lot_before_and_after_the_cut(session: Session) -> None:
    """La coupe est une seule ligne ; une fois finie, elle attend les lots."""
    order = _running_order(session)
    other = create_order(
        session,
        FakeShop({"H-S": "active"}),
        order.article,
        {"H-S": 5},
        date(2027, 1, 5),
        actor="owner",
    )
    assert [w.id for w in orders_with_lots(session)] == [order.id]  # brouillon : pas encore là
    launch_order(session, other, actor="owner")
    first, _ = orders_with_lots(session)  # échéance la plus proche d'abord
    (lot,) = first.lots
    assert (first.id, lot.state, lot.number) == (other.id, LotState.TODO, None)
    assert lot.stages == (Stage.NOW, Stage.LATER)
    (cut,) = cutting_cards(session, other)
    open_blockage(session, BlockageCause.MATERIAL, card_id=cut.id, at=NOW, actor="owner")
    (lot,) = orders_with_lots(session)[0].lots
    assert (lot.state, lot.cause) == (LotState.BLOCKED, BlockageCause.MATERIAL)
    cut.status = CardStatus.DONE
    session.flush()
    (lot,) = orders_with_lots(session)[0].lots
    assert lot.state is LotState.TO_SPLIT


def test_yesterday_is_not_done_today(session: Session) -> None:
    _running_order(session)
    todo = build_todo(session, NOW + timedelta(days=1))
    assert todo.finished == [] and len(todo.orders) == 1


def test_shipment_received_today(session: Session) -> None:
    order = _running_order(session)
    shipment = validate_shipment(session, order, actor="owner")
    assert build_todo(session, NOW).sent == []  # en attente : pas encore fait
    send_shipment(session, FakeShop({"H-S": "active"}), shipment, actor="owner")
    shipment.sent_at = NOW
    session.flush()
    assert build_todo(session, NOW).sent == [Sent(order.id, "Hoodie", 10)]
    assert build_todo(session, NOW + timedelta(days=1)).sent == []


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), clock=lambda: NOW, replan_check_seconds=None)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _running_order(s)
        s.commit()
    with TestClient(app) as c:
        login_owner(c)
        yield c


def test_page_never_names_a_worker(client: TestClient) -> None:
    page = client.get("/a-faire").text
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    ship = translate("fr", "decision.what.ship")
    assert str(escape(ship)) in main
    assert "Assemblage" in main
    lots = main.split('id="commande-1"', 1)[1].split("</article>", 1)[0]
    assert "Lot 1" in lots and "Lot 2" in lots  # les lots sont rangés sous leur commande
    assert str(escape(translate("fr", "lot.state.running", operation="Assemblage"))) in lots
    assert "Amel" not in main and "A1" not in main
    assert "<form" not in main.split('id="todo-orders"', 1)[0]  # rien ne se décide ici


def test_menu_shows_how_many_decisions_wait(client: TestClient) -> None:
    menu = client.get("/ordres").text.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert 'href="/a-faire"' in menu
    assert str(escape(translate("fr", "nav.waiting", count=1))) in menu


def test_chat_stays_on_the_page(client: TestClient) -> None:
    assert 'name="screen" value="/a-faire"' in client.get("/a-faire").text
