from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    CardKind,
    Event,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    Punch,
    Variant,
)
from tests.database import database_url
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 1, 4, 8, 0)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ATELIER_MEDIAN_MIN_BATCHES", "1")
    app = create_app(database_url=database_url(), clock=clock)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _post(client: TestClient, url: str, body: str) -> "object":
    return client.post(url, content=body, headers=FORM)


def _seed_card(client: TestClient) -> int:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        op = Operation(code="ASM", name="Assemblage")
        article = Article(name="Hoodie")
        order = ProductionOrder(article=article, due_date=date(2027, 1, 10))
        order.lines.append(OrderLine(variant=Variant(article=article, sku="H-S"), quantity=10))
        order.steps.append(OrderStep(position=0, operation=op, estimated_seconds_per_piece=60))
        order.status = OrderStatus.LAUNCHED
        card = Card(order=order, kind=CardKind.BATCH, operation=op, quantity=10)
        s.add(card)
        s.commit()
        return card.id


def test_owner_adds_a_worker(client: TestClient) -> None:
    assert _post(client, "/ouvrieres", "code=a12&first_name=Prénom").status_code == 303
    page = client.get("/ouvrieres").text
    assert "A12" in page
    assert _post(client, "/ouvrieres", "code=A12&first_name=Autre").status_code == 422


def test_worker_code_field_says_the_expected_format(client: TestClient) -> None:
    page = client.get("/ouvrieres").text
    assert 'pattern="[A-Za-z0-9]{2,16}"' in page
    assert "sans tiret ni espace (ex. BROD01)" in page


def test_unknown_code_is_refused(client: TestClient) -> None:
    response = client.post("/pointage", content="code=NOPE&action=arrival", headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "punch.error.unknown_worker")) in response.text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Punch).count() == 0


def test_full_day_with_real_minutes(client: TestClient, clock: Clock) -> None:
    card_id = _seed_card(client)
    _post(client, "/ouvrieres", "code=A12&first_name=Prénom")

    ok = client.post("/pointage", content="code=a12&action=arrival", headers=FORM)
    assert ok.status_code == 200
    assert escape(translate("fr", "punch.ok.arrival", name="Prénom", time="09:00")) in ok.text

    clock.now += timedelta(minutes=5)
    client.post("/pointage", content=f"code=A12&action=card_start&card={card_id}", headers=FORM)
    clock.now += timedelta(minutes=17)
    end = client.post("/pointage", content=f"code=A12&action=card_end&card={card_id}", headers=FORM)
    assert end.status_code == 200
    expected = translate(
        "fr", "punch.ok.card_end", name="Prénom", card=card_id, time="09:22", minutes=17
    )
    assert escape(expected) in end.text

    clock.now += timedelta(hours=8)
    assert (
        client.post("/pointage", content="code=A12&action=departure", headers=FORM).status_code
        == 200
    )


def test_refusal_message_comes_from_catalog(client: TestClient) -> None:
    _post(client, "/ouvrieres", "code=A12&first_name=Prénom")
    response = client.post("/pointage", content="code=A12&action=departure", headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "punch.error.not_present")) in response.text


@pytest.mark.parametrize("body", ["code=A12&action=card_start&card=abc", "code=A12&action=fly"])
def test_bad_punch_forms(client: TestClient, body: str) -> None:
    _post(client, "/ouvrieres", "code=A12&first_name=Prénom")
    assert client.post("/pointage", content=body, headers=FORM).status_code == 422


def test_first_name_never_in_journal(client: TestClient) -> None:
    _post(client, "/ouvrieres", "code=A12&first_name=Prénomsecret")
    client.post("/pointage", content="code=A12&action=arrival", headers=FORM)
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        for ev in s.query(Event):
            assert "Prénomsecret" not in str(ev.payload)


def test_order_page_shows_estimate_and_real_time(client: TestClient, clock: Clock) -> None:
    card_id = _seed_card(client)
    _post(client, "/ouvrieres", "code=A12&first_name=Prénom")
    page = client.get("/ordres/1").text
    assert escape(translate("fr", "times.not_enough", count=0, needed=1)) in page

    client.post("/pointage", content="code=A12&action=arrival", headers=FORM)
    client.post("/pointage", content=f"code=A12&action=card_start&card={card_id}", headers=FORM)
    clock.now += timedelta(minutes=20)  # 10 pièces -> 120 s par pièce
    client.post("/pointage", content=f"code=A12&action=card_end&card={card_id}", headers=FORM)
    page = client.get("/ordres/1").text
    assert translate("fr", "steps.minutes_value", minutes="1") in page
    assert translate("fr", "steps.minutes_value", minutes="2") in page


def test_departure_with_a_card_in_progress_is_accepted(client: TestClient, clock: Clock) -> None:
    card_id = _seed_card(client)
    _post(client, "/ouvrieres", "code=A12&first_name=Prénom")
    client.post("/pointage", content="code=A12&action=arrival", headers=FORM)
    client.post("/pointage", content=f"code=A12&action=card_start&card={card_id}", headers=FORM)
    clock.now += timedelta(hours=8)
    response = client.post("/pointage", content="code=A12&action=departure", headers=FORM)
    assert response.status_code == 200
    expected = translate(
        "fr", "punch.ok.departure_paused", name="Prénom", time="17:00", card=card_id
    )
    assert escape(expected) in response.text


def test_exit_and_return_on_the_punch_screen(client: TestClient, clock: Clock) -> None:
    card_id = _seed_card(client)
    _post(client, "/ouvrieres", "code=A12&first_name=Prénom")
    page = client.get("/pointage").text
    client.post("/pointage", content="code=A12&action=arrival", headers=FORM)
    client.post("/pointage", content=f"code=A12&action=card_start&card={card_id}", headers=FORM)
    clock.now += timedelta(minutes=30)
    out = client.post("/pointage", content="code=A12&action=exit", headers=FORM)
    assert out.status_code == 200
    expected = translate("fr", "punch.ok.exit_paused", name="Prénom", time="09:30", card=card_id)
    assert escape(expected) in out.text
    # Aucun champ de motif à l'écran.
    assert "motif" not in page.lower() and "reason" not in page.lower()
    clock.now += timedelta(minutes=20)
    back = client.post("/pointage", content="code=A12&action=return", headers=FORM)
    assert back.status_code == 200
    expected = translate("fr", "punch.ok.return_resumed", name="Prénom", time="09:50", card=card_id)
    assert escape(expected) in back.text
    again = client.post("/pointage", content="code=A12&action=return", headers=FORM)
    assert again.status_code == 422
    assert escape(translate("fr", "punch.error.not_out")) in again.text
