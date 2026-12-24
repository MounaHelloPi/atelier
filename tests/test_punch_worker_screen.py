"""Pointage en deux temps (tâche 3.8, ADR 0027) : le code, puis le prénom et le lot proposé."""

import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.blockages import open_blockage
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Assignment,
    BlockageCause,
    Card,
    CardKind,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    Plan,
    PlanStatus,
    ProductionOrder,
    Punch,
    Variant,
)
from atelier.planning.service import set_skills
from atelier.punching import create_worker, find_worker
from tests.database import database_url
from tests.owner import define_owner_password

FORM = {"content-type": "application/x-www-form-urlencoded"}
T0 = datetime(2027, 1, 4, 8, 0)


class Clock:
    now = T0

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(clock: Clock) -> Iterator[TestClient]:
    """Trois lots d'assemblage ; le plan validé donne les deux premiers à ZK7Q."""
    app = create_app(database_url=database_url(), clock=clock, replan_check_seconds=None)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        op, article = Operation(code="ASM", name="Assemblage"), Article(name="Hoodie")
        variant = Variant(article=article, sku="H-S")
        order = ProductionOrder(
            article=article, due_date=date(2026, 12, 20), status=OrderStatus.IN_PRODUCTION
        )
        order.lines.append(OrderLine(variant=variant, quantity=30))
        order.steps.append(OrderStep(position=0, operation=op, estimated_seconds_per_piece=60))
        s.add(order)
        cards = [
            Card(
                order=order,
                kind=CardKind.BATCH,
                operation=op,
                variant=variant,
                batch_number=n,
                quantity=10,
            )
            for n in (1, 2, 3)
        ]
        s.add_all(cards)
        worker = create_worker(s, "ZK7Q", "Amel", actor="owner")
        create_worker(s, "WX4R", "Nour", actor="owner")
        s.flush()
        rows = [
            Assignment(card_id=c.id, worker_id=worker.id, position=i)
            for i, c in enumerate(cards[:2])
        ]
        s.add(Plan(status=PlanStatus.VALIDATED, assignments=rows))
        s.commit()
        app.state.ids = [c.id for c in cards]
    with TestClient(app, follow_redirects=False) as c:
        define_owner_password(app)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _post(client: TestClient, **fields: object) -> str:
    body = "&".join(f"{k}={v}" for k, v in fields.items())
    return client.post("/pointage", content=body, headers=FORM).text


def _buttons(page: str) -> list[str]:
    return re.findall(r'name="action" value="(\w+)"', page.split("<details", 1)[0])


def _visible(page: str) -> str:
    return re.sub(r"<[^>]*>", " ", page.split("<body", 1)[1])


def _proposed(page: str) -> str:
    return re.findall(r'type="hidden" name="card" value="(\d*)"', page)[0]


def test_first_screen_asks_only_for_the_code(client: TestClient) -> None:
    page = client.get("/pointage").text
    assert re.findall(r'<input[^>]*name="(\w+)"', page) == ["code"]
    assert _buttons(page) == []


def test_code_alone_records_nothing_and_greets(client: TestClient) -> None:
    page = _post(client, code="zk7q")
    assert escape(translate("fr", "punch.hello", name="Amel")) in page
    assert _buttons(page) == ["arrival"]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Punch).count() == 0


def test_whole_day_without_typing_a_card_number(client: TestClient, clock: Clock) -> None:
    first, second, _ = client.app_state.ids  # type: ignore[attr-defined]
    page = _post(client, code="ZK7Q", action="arrival")
    assert _buttons(page) == ["card_start", "exit", "departure"]
    assert _proposed(page) == str(first)

    clock.now += timedelta(minutes=1)
    page = _post(client, code="ZK7Q", action="card_start", card=_proposed(page))
    assert 'name="code" required' in page  # l'écran est rendu à la personne suivante

    page = _post(client, code="ZK7Q")
    assert _buttons(page) == ["card_end", "exit", "departure"]
    clock.now += timedelta(minutes=20)
    page = _post(client, code="ZK7Q", action="card_end", card=_proposed(page))
    assert _proposed(page) == str(second)  # la suite est proposée tout de suite

    _post(client, code="ZK7Q", action="exit")
    page = _post(client, code="ZK7Q")
    assert _buttons(page) == ["return", "departure"]
    page = _post(client, code="ZK7Q", action="return")
    assert _buttons(page) == ["card_start", "exit", "departure"]


def test_worker_without_a_planned_card_can_start_another(client: TestClient) -> None:
    third = client.app_state.ids[2]  # type: ignore[attr-defined]
    page = _post(client, code="WX4R", action="arrival")
    assert _buttons(page) == ["exit", "departure"]
    assert escape(translate("fr", "punch.no_card")) in page
    assert "<details" in page and f'name="card" value="{third}"' in page
    assert 'inputmode="numeric"' not in page  # aucun numéro à taper
    _post(client, code="WX4R", action="card_start", card=third)
    assert _proposed(_post(client, code="WX4R")) == str(third)


def test_code_is_neither_in_the_address_nor_visible(client: TestClient) -> None:
    response = client.post("/pointage", content="code=ZK7Q", headers=FORM)
    assert response.status_code == 200 and "location" not in response.headers
    assert "ZK7Q" not in _visible(response.text)
    assert response.headers["cache-control"] == "no-store"


def test_screen_returns_to_the_code_by_itself(client: TestClient) -> None:
    page = _post(client, code="ZK7Q")
    assert 'http-equiv="refresh" content="30;url=/pointage"' in page
    # Écran du code : seul le message disparaît, une saisie commencée n'est pas effacée.
    page = _post(client, code="NOPE")
    assert 'http-equiv="refresh"' not in page
    assert 'id="message" hx-get="/pointage" hx-select="#message"' in page


def test_refusal_keeps_the_worker_on_her_screen(client: TestClient) -> None:
    _post(client, code="ZK7Q", action="arrival")
    body = "code=ZK7Q&action=card_start&card=999"
    response = client.post("/pointage", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "punch.error.unknown_card")) in response.text
    assert escape(translate("fr", "punch.hello", name="Amel")) in response.text


def test_no_delay_duration_or_due_date_on_screen(client: TestClient, clock: Clock) -> None:
    page = _post(client, code="ZK7Q", action="arrival")
    card = _proposed(page)
    clock.now += timedelta(minutes=5)  # fin à 09:52 : « 47 » ne peut être qu'une durée
    _post(client, code="ZK7Q", action="card_start", card=card)
    clock.now += timedelta(minutes=47)
    page = _post(client, code="ZK7Q", action="card_end", card=card)
    text = _visible(page).lower()
    for word in ("47", "retard", "durée", "échéance", "20/12", "2026-12-20"):
        assert word not in text, word


def test_other_lots_are_the_ones_she_knows(client: TestClient) -> None:
    first, second, third = client.app_state.ids  # type: ignore[attr-defined]
    page = _post(client, code="ZK7Q", action="arrival")
    others = re.findall(r'type="submit" name="card" value="(\d+)"', page)
    assert others == [str(second), str(third)] and _proposed(page) == str(first)
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        broderie = Operation(code="BRO", name="Broderie")
        s.add(broderie)
        s.flush()
        set_skills(s, find_worker(s, "ZK7Q"), {broderie.id}, can_cut=False, actor="owner")
        s.commit()
    assert 'type="submit" name="card"' not in _post(client, code="ZK7Q")


def test_keypad_has_the_letters_of_the_codes_only_when_few(client: TestClient) -> None:
    page = client.get("/pointage").text
    assert re.findall(r'data-key="(\w+)"', page) == [*"123456789", *"KQRWXZ", "0"]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        create_worker(s, "ABC1", "Lina", actor="owner")
        s.commit()
    assert re.findall(r'data-key="(\w+)"', client.get("/pointage").text) == [*"1234567890"]


def test_a_blocked_lot_is_not_offered(client: TestClient) -> None:
    _, second, third = client.app_state.ids  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        open_blockage(s, BlockageCause.MATERIAL, at=T0, actor="owner", card_id=third)
        s.commit()
    page = _post(client, code="ZK7Q", action="arrival")
    assert re.findall(r'type="submit" name="card" value="(\d+)"', page) == [str(second)]
