"""Écrans des imprévus (tâche 2.3)."""

from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Event, Incident, IncidentStatus, Plan, PunchKind
from atelier.punching import create_worker, punch
from tests.fake_anthropic import FakeClient, Response, connection_error, submit, tool_use
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
T0 = datetime(2027, 1, 4, 8, 0)


class Script:
    def __init__(self) -> None:
        self.next: list[Response | Exception] = []
        self.clients: list[FakeClient] = []

    def __call__(self) -> FakeClient:
        client = FakeClient(*self.next)
        self.clients.append(client)
        return client


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script) -> Iterator[TestClient]:
    app = create_app(
        database_url="sqlite://",
        clock=lambda: T0 + timedelta(hours=2),
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        create_worker(s, "A1", "Amel", actor="owner")
        punch(s, "A1", PunchKind.ARRIVAL, at=T0)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _reading(questions: list[str]) -> Response:
    payload = {"reformulation": "Panne de la surjeteuse depuis 10 h.", "questions": questions}
    return Response(content=[tool_use("submit_incident", payload)])


def _post(client: TestClient, url: str, body: str) -> object:
    return client.post(url, content=body.encode(), headers=FORM)


def test_not_in_menu_but_still_reachable(client: TestClient) -> None:
    # Le chat enregistre les imprévus ; la page garde la liste et le formulaire de secours.
    menu = client.get("/").text.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert 'href="/imprevus"' not in menu
    assert 'href="/imprevus"' in client.get("/blocages").text


def test_reminder_not_to_write_names(client: TestClient) -> None:
    page = client.get("/imprevus").text
    assert escape(translate("fr", "incident.reminder")) in page


def test_first_name_is_refused_and_nothing_sent(client: TestClient, script: Script) -> None:
    response = _post(client, "/imprevus", "text=Amel+est+malade")
    assert response.status_code == 422  # type: ignore[attr-defined]
    assert escape(translate("fr", "incident.error.name")) in response.text  # type: ignore[attr-defined]
    # Le texte saisi est rendu pour être corrigé, mais rien n'est enregistré ni envoyé.
    assert script.clients == []
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Incident).count() == 0


def test_full_path_reading_answer_plan(client: TestClient, script: Script) -> None:
    script.next = [_reading(["Combien de temps ?"])]
    response = _post(client, "/imprevus", "text=La+surjeteuse+est+en+panne&day_incomplete=on")
    assert response.status_code == 303  # type: ignore[attr-defined]
    url = response.headers["location"]  # type: ignore[attr-defined]
    page = client.get(url).text
    assert "Panne de la surjeteuse depuis 10 h." in page
    assert "Combien de temps ?" in page
    assert escape(translate("fr", "incident.day_incomplete_yes")) in page

    script.next = [submit([], alerts=["Échéance menacée"])]
    answered = _post(client, f"{url}/plan", "answer=Toute+la+journ%C3%A9e")
    assert answered.status_code == 303  # type: ignore[attr-defined]
    assert answered.headers["location"] == "/plan"  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        incident = s.query(Incident).one()
        assert incident.status is IncidentStatus.PLANNED and incident.day_incomplete
        assert s.query(Plan).count() == 1
    sent = script.clients[-1].messages.sent_text()
    assert "Toute la journée" in sent and "Amel" not in sent
    # Une seule réponse : le formulaire disparaît.
    assert 'action="' + url + '/plan"' not in client.get(url).text


def test_model_down_then_read_again(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    url = _post(client, "/imprevus", "text=Coupure").headers["location"]  # type: ignore[attr-defined]
    page = client.get(url).text
    assert escape(translate("fr", "incident.not_read")) in page
    script.next = [_reading([])]
    assert _post(client, f"{url}/lecture", "").status_code == 303  # type: ignore[attr-defined]
    assert "Panne de la surjeteuse" in client.get(url).text


def test_refused_plan_shows_its_reasons(client: TestClient, script: Script) -> None:
    script.next = [_reading([])]
    url = _post(client, "/imprevus", "text=Coupure").headers["location"]  # type: ignore[attr-defined]
    script.next = [submit([(999, "A1", 0)])]
    response = _post(client, f"{url}/plan", "answer=")
    assert response.headers["location"].startswith("/plan?refus=")  # type: ignore[attr-defined]


def test_mark_day_incomplete_later(client: TestClient, script: Script) -> None:
    script.next = [_reading([])]
    url = _post(client, "/imprevus", "text=Coupure").headers["location"]  # type: ignore[attr-defined]
    assert _post(client, f"{url}/journee", "").status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Incident).one().day_incomplete
        assert s.query(Event).filter_by(kind="incident.day_incomplete").count() == 1
    assert escape(translate("fr", "incident.day_incomplete_yes")) in client.get("/imprevus").text


def test_unknown_incident_is_404(client: TestClient) -> None:
    assert client.get("/imprevus/99").status_code == 404
