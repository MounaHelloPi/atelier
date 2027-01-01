"""Écran de correction des pointages (tâche 2.4)."""

from collections.abc import Iterator
from datetime import datetime, timedelta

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
    CardStatus,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    Punch,
    PunchCorrection,
    PunchKind,
    Variant,
    Worker,
)
from atelier.punching import card_duration_seconds, create_worker, punch
from tests.database import database_url
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
T0 = datetime(2027, 1, 4, 8, 0)  # UTC ; 9 h à l'atelier (Africa/Tunis)


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(
        database_url=database_url(), clock=lambda: T0 + timedelta(days=1), replan_check_seconds=None
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        create_worker(s, "A12", "Prénom", actor="owner")
        punch(s, "A12", PunchKind.ARRIVAL, at=T0)
        s.commit()
        app.state.worker_id = s.query(Worker).one().id
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _url(client: TestClient) -> str:
    return f"/ouvrieres/{client.app_state.worker_id}/pointages"  # type: ignore[attr-defined]


def _post(client: TestClient, url: str, body: str) -> object:
    return client.post(url, content=body.encode(), headers=FORM)


def test_link_from_workers_and_history(client: TestClient) -> None:
    assert f'href="{_url(client)}"' in client.get("/ouvrieres").text
    page = client.get(_url(client)).text
    assert escape(translate("fr", "correction.day", date="04/01/2027", count=1)) in page
    assert "<b>09:00</b>" in page  # heure de l'atelier
    assert escape(translate("fr", "punch.arrival")) in page


def test_add_a_forgotten_departure_in_workshop_time(client: TestClient) -> None:
    body = "kind=departure&date=2027-01-04&time=17%3A30&card=&reason=Oubli+du+soir"
    assert _post(client, _url(client), body).status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        added = s.query(Punch).filter_by(kind=PunchKind.DEPARTURE).one()
        assert added.at == datetime(2027, 1, 4, 16, 30)  # stocké en UTC
    page = client.get(_url(client)).text
    assert escape(translate("fr", "correction.added", reason="Oubli du soir")) in page


def test_reason_is_mandatory_on_screen(client: TestClient) -> None:
    response = _post(client, _url(client), "kind=arrival&date=2027-01-04&time=08%3A00&reason=")
    assert response.status_code == 422  # type: ignore[attr-defined]
    assert escape(translate("fr", "correction.error.reason")) in response.text  # type: ignore[attr-defined]


def test_unreadable_date_is_refused(client: TestClient) -> None:
    body = "kind=arrival&date=demain&time=08%3A00&reason=Oubli"
    response = _post(client, _url(client), body)
    assert response.status_code == 422  # type: ignore[attr-defined]
    assert escape(translate("fr", "correction.error.time")) in response.text  # type: ignore[attr-defined]


def test_cancel_a_punch(client: TestClient) -> None:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        punch_id = s.query(Punch).one().id
    url = f"{_url(client)}/{punch_id}/annuler"
    assert _post(client, url, "reason=Code+tap%C3%A9+par+erreur").status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(PunchCorrection).one().reason == "Code tapé par erreur"
        assert s.query(Punch).count() == 1  # toujours là
    page = client.get(_url(client)).text
    assert escape(translate("fr", "correction.cancelled", reason="Code tapé par erreur")) in page
    assert f'action="{url}"' not in page  # plus de bouton d'annulation


def test_unknown_worker_is_404(client: TestClient) -> None:
    assert client.get("/ouvrieres/99/pointages").status_code == 404


def _text(response: object) -> str:
    return response.text  # type: ignore[attr-defined,no-any-return]


def test_corrections_are_confirmed(client: TestClient) -> None:
    body = "kind=departure&date=2027-01-04&time=17%3A30&reason=Oubli"
    added = _post(client, _url(client), body).headers["location"]  # type: ignore[attr-defined]
    said = {"punch": translate("fr", "punch.departure"), "date": "04/01/2027", "time": "17:30"}
    assert str(escape(translate("fr", "correction.done_added", **said))) in client.get(added).text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        punch_id = s.query(Punch).filter_by(kind=PunchKind.DEPARTURE).one().id
    url = f"{_url(client)}/{punch_id}/annuler"
    gone = _post(client, url, "reason=Erreur").headers["location"]  # type: ignore[attr-defined]
    said_gone = str(escape(translate("fr", "correction.done_cancelled", **said)))
    assert said_gone in client.get(gone).text
    assert said_gone not in client.get(_url(client)).text


def test_a_refused_addition_keeps_what_was_typed(client: TestClient) -> None:
    body = "kind=card_end&date=2027-01-04&time=17%3A30&end_card=&reason=Oubli+du+soir"
    page = _text(_post(client, _url(client), body))
    assert str(escape(translate("fr", "correction.error.no_card"))) in page
    assert '<option value="card_end" selected>' in page
    for value in ("2027-01-04", "17:30", "Oubli du soir"):
        assert f'value="{value}"' in page


def test_the_same_punch_is_not_added_twice(client: TestClient) -> None:
    body = "kind=departure&date=2027-01-04&time=17%3A30&reason=Oubli"
    _post(client, _url(client), body)
    again = _text(_post(client, _url(client), body))
    assert str(escape(translate("fr", "correction.error.already_added"))) in again


def test_a_forgotten_end_is_chosen_by_name(client: TestClient) -> None:
    """Fin oubliée, puis départ : le lot est en pause. Annuler le départ, ajouter la fin, remettre
    le départ ; le lot se choisit par son nom, sans numéro."""
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        article = Article(name="Robe")
        order = ProductionOrder(
            article=article, due_date=T0.date(), status=OrderStatus.IN_PRODUCTION
        )
        variant = Variant(article=article, sku="ROBE-NOIR-40")
        order.lines.append(OrderLine(variant=variant, quantity=10))
        work = Operation(code="ASM", name="Montage")
        order.steps.append(OrderStep(operation=work, position=0, estimated_seconds_per_piece=60))
        card = Card(
            order=order,
            kind=CardKind.BATCH,
            operation=work,
            variant=variant,
            batch_number=1,
            quantity=10,
        )
        s.add(card)
        s.flush()
        punch(s, "A12", PunchKind.CARD_START, at=T0 + timedelta(hours=1), card_id=card.id)
        left = punch(s, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=8))
        s.commit()
        card_id, left_id = card.id, left.id

    page = client.get(_url(client)).text
    assert f'<option value="{card_id}">Montage · lot 1, Robe, commande' in page
    assert page.count("/annuler") == 2  # l'arrivée et le départ, pas le début du lot

    end = f"kind=card_end&date=2027-01-04&time=16%3A00&end_card={card_id}&reason=Oubli"
    refused = _text(_post(client, _url(client), end))
    assert str(escape(translate("fr", "correction.error.paused"))) in refused
    _post(client, f"{_url(client)}/{left_id}/annuler", "reason=Fin+a+remettre")
    assert _post(client, _url(client), end).status_code == 303  # type: ignore[attr-defined]
    leave = "kind=departure&date=2027-01-04&time=17%3A00&reason=Remis"
    assert _post(client, _url(client), leave).status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        done = s.get_one(Card, card_id)
        assert done.status is CardStatus.DONE
        assert card_duration_seconds(s, done) == 6 * 3600
