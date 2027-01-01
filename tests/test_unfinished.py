"""Lots commencés et pas finis : temps qui reste, et signalement le lendemain (ADR 0070)."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.blockages import open_blockage
from atelier.db import create_all
from atelier.home import build_home, build_waiting
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Operation,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    PunchKind,
    Variant,
    Worker,
)
from atelier.planning.planner import card_minutes
from atelier.planning.schemas import CardView
from atelier.planning.service import build_snapshot, set_skills
from atelier.punching import create_worker, operation_time, punch, worked_time
from tests.database import database_url
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)  # lundi, 9 h à l'atelier
TOMORROW = T0 + timedelta(days=1)
FORM = {"content-type": "application/x-www-form-urlencoded"}


def _lot(session: Session) -> Card:
    """Un lot de 60 pièces à 1 minute ; A1 sait le faire et arrive lundi à 9 h."""
    operation = Operation(code="ASM", name="Assemblage")
    article = Article(name="Hoodie")
    variant = Variant(article=article, sku="H-S")
    order = ProductionOrder(
        article=article, due_date=date(2027, 1, 20), status=OrderStatus.IN_PRODUCTION
    )
    order.steps = [OrderStep(position=0, operation=operation, estimated_seconds_per_piece=60)]
    session.add_all([operation, article, variant, order])
    session.flush()
    card = Card(
        order_id=order.id,
        kind=CardKind.BATCH,
        batch_number=1,
        operation_id=operation.id,
        variant_id=variant.id,
        quantity=60,
    )
    session.add(card)
    worker = create_worker(session, "A1", "Amel", actor="owner")
    set_skills(session, worker, {operation.id}, can_cut=False, actor="owner")
    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    session.flush()
    return card


def _start(session: Session, card: Card) -> None:
    punch(session, "A1", PunchKind.CARD_START, at=T0, card_id=card.id)


def _view(session: Session, at: datetime) -> CardView:
    (view,) = build_snapshot(session, at, min_batches=5).cards
    return view


def test_a_started_lot_counts_for_what_is_left(session: Session) -> None:
    card = _lot(session)
    assert card_minutes(_view(session, T0)) == 60
    _start(session, card)
    assert card_minutes(_view(session, T0 + timedelta(minutes=20))) == 40  # en cours
    punch(session, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(minutes=45))
    view = _view(session, TOMORROW)
    assert (view.status, view.estimated_minutes, card_minutes(view)) == ("paused", 60, 15)


def test_a_lot_longer_than_planned_keeps_a_tenth(session: Session) -> None:
    _start(session, _lot(session))
    assert card_minutes(_view(session, T0 + timedelta(hours=3))) == 6


def test_a_forgotten_night_is_not_working_time(session: Session) -> None:
    _start(session, _lot(session))
    assert card_minutes(_view(session, TOMORROW)) == 60


def test_a_night_never_enters_the_measured_time(session: Session) -> None:
    """Départ oublié, puis lot fini le lendemain avant toute correction (ADR 0071)."""
    card = _lot(session)
    _start(session, card)
    punch(session, "A1", PunchKind.ARRIVAL, at=TOMORROW)
    punch(session, "A1", PunchKind.CARD_END, at=TOMORROW + timedelta(minutes=10), card_id=card.id)
    time = worked_time(session, card)
    assert (time.seconds, time.complete) == (0, False)
    measured = operation_time(
        session, card.operation_id or 0, estimated_seconds_per_piece=60, min_batches=1
    )
    assert measured.batches_measured == 0 and measured.used_seconds_per_piece == 60


def test_a_lot_paused_at_night_is_still_measured(session: Session) -> None:
    card = _lot(session)
    _start(session, card)
    punch(session, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(minutes=45))
    punch(session, "A1", PunchKind.ARRIVAL, at=TOMORROW)
    punch(session, "A1", PunchKind.CARD_START, at=TOMORROW, card_id=card.id)
    punch(session, "A1", PunchKind.CARD_END, at=TOMORROW + timedelta(minutes=15), card_id=card.id)
    time = worked_time(session, card)
    assert (time.seconds, time.complete) == (3600, True)


def test_morning_counts_lots_paused_the_day_before(session: Session) -> None:
    card = _lot(session)
    _start(session, card)
    leaving = T0 + timedelta(minutes=45)
    punch(session, "A1", PunchKind.DEPARTURE, at=leaving)
    assert build_home(session, leaving).unfinished == 0  # le soir même, rien à dire
    home = build_home(session, TOMORROW)
    assert home.unfinished == 1 and home.decisions == []
    blocked = open_blockage(
        session, BlockageCause.MATERIAL, at=TOMORROW, actor="owner", card_id=card.id
    )
    assert build_home(session, TOMORROW).unfinished == 0
    blocked.closed_at = TOMORROW
    session.flush()
    punch(session, "A1", PunchKind.ARRIVAL, at=TOMORROW)
    punch(session, "A1", PunchKind.CARD_START, at=TOMORROW, card_id=card.id)
    assert build_home(session, TOMORROW).unfinished == 0


def test_forgotten_departure_waits_for_the_owner(session: Session) -> None:
    _start(session, _lot(session))
    assert build_home(session, T0 + timedelta(hours=8)).decisions == []
    home = build_home(session, TOMORROW)
    worker = session.query(Worker).one()
    (decision,) = home.decisions
    assert decision.kind == "departure" and home.unfinished == 0
    assert decision.url == f"/ouvrieres/{worker.id}/pointages?depart_oublie=2027-01-04"
    assert "Amel" not in str(decision)
    assert build_waiting(session, TOMORROW)["all"] == 1


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), clock=lambda: TOMORROW, replan_check_seconds=None)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _start(s, _lot(s))
        s.commit()
        app.state.card_id = s.query(Card).one().id
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def test_from_home_only_the_time_is_left_to_write(client: TestClient) -> None:
    home = client.get("/").text
    label = str(escape(translate("fr", "decision.what.departure")))
    assert label in home and label in client.get("/a-faire").text
    url = "/ouvrieres/1/pointages"
    page = client.get(f"{url}?depart_oublie=2027-01-04").text
    assert escape(translate("fr", "correction.forgotten", date="04/01/2027")) in page
    assert '<option value="departure" selected>' in page
    assert 'value="2027-01-04"' in page and 'value="Départ oublié"' in page
    body = "kind=departure&date=2027-01-04&time=09%3A45&reason=Oubli"
    assert client.post(url, content=body, headers=FORM).status_code == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Card, client.app_state.card_id).status is CardStatus.PAUSED  # type: ignore[attr-defined]
        assert card_minutes(_view(s, TOMORROW)) == 15
    home = client.get("/").text
    assert label not in home
    assert escape(translate("fr", "home.unfinished", count=1)) in home
