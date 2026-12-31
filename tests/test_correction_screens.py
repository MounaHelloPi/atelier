"""Écran de correction des pointages (tâche 2.4)."""

from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Punch, PunchCorrection, PunchKind, Worker
from atelier.punching import create_worker, punch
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
