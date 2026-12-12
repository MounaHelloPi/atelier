from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.cutting import cutting_cards, record_cut
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    CardKind,
    Operation,
    Plan,
    PlanStatus,
    PunchKind,
    Worker,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning.service import set_skills
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from tests.fake_anthropic import FakeClient, Response, connection_error, submit

FORM = {"content-type": "application/x-www-form-urlencoded"}
T0 = datetime(2027, 1, 4, 8, 0)


class Script:
    """Réponses du faux agent, une liste par clic sur « Demander un plan »."""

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
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        asm, fin = Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")
        article = Article(name="Hoodie")
        s.add_all([asm, fin, article])
        s.flush()
        save_tech_sheet(
            s,
            article,
            instructions="",
            steps=[
                StepInput(operation_id=asm.id, estimated_seconds_per_piece=60),
                StepInput(operation_id=fin.id, estimated_seconds_per_piece=30),
            ],
            actor="owner",
        )
        order = create_order(
            s, FakeShop({"H-S": "active"}), article, {"H-S": 10}, date(2027, 1, 10), actor="owner"
        )
        launch_order(s, order, actor="owner")
        create_worker(s, "A1", "Prénomun", actor="owner")
        create_worker(s, "B2", "Prénomdeux", actor="owner")
        workers = {w.code: w for w in s.query(Worker)}
        set_skills(s, workers["A1"], {asm.id, fin.id}, can_cut=False, actor="owner")
        set_skills(s, workers["B2"], {fin.id}, can_cut=True, actor="owner")
        punch(s, "B2", PunchKind.ARRIVAL, at=T0)
        cut = cutting_cards(s, order)[0]
        punch(s, "B2", PunchKind.CARD_START, at=T0, card_id=cut.id)
        punch(s, "B2", PunchKind.CARD_END, at=T0 + timedelta(minutes=30), card_id=cut.id)
        record_cut(s, cut, 10, default_batch_size=10, actor="owner")
        punch(s, "A1", PunchKind.ARRIVAL, at=T0 + timedelta(minutes=40))
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _cards(client: TestClient) -> dict[str, int]:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        batches = s.query(Card).filter_by(kind=CardKind.BATCH).all()
        return {b.operation.code: b.id for b in batches if b.operation}


def _post(client: TestClient, url: str, body: str = "") -> object:
    return client.post(url, content=body, headers=FORM)


def test_plan_page_shows_rules_and_no_plan(client: TestClient) -> None:
    page = client.get("/plan").text
    assert escape(translate("fr", "plan.none")) in page
    assert "Commande urgente d" in page


def test_proposal_then_validation(client: TestClient, script: Script) -> None:
    cards = _cards(client)
    script.next = [submit([(cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0)])]
    response = _post(client, "/plan/proposer")
    assert response.status_code == 303  # type: ignore[attr-defined]
    assert response.headers["location"] == "/plan"  # type: ignore[attr-defined]
    page = client.get("/plan").text
    assert escape(translate("fr", "plan.pending_alert")) in page
    assert escape(translate("fr", "plan.change", card=cards["FIN"], before="-", after="B2")) in page
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan_id = s.query(Plan).one().id
    assert _post(client, f"/plan/{plan_id}/valider").status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Plan, plan_id).status is PlanStatus.VALIDATED  # type: ignore[union-attr]
    # Un plan est suivi : le bouton devient « Replanifier » (tâche 2.1).
    page = client.get("/plan").text
    assert escape(translate("fr", "plan.replan")) in page
    assert escape(translate("fr", "plan.propose")) not in page


def test_refused_plan_is_not_displayed(client: TestClient, script: Script) -> None:
    cards = _cards(client)
    script.next = [submit([(cards["ASM"], "B2", 0), (cards["FIN"], "B2", 1)])]
    response = _post(client, "/plan/proposer")
    location = response.headers["location"]  # type: ignore[attr-defined]
    assert location.startswith("/plan?refus=")
    page = client.get(location)
    assert page.status_code == 422
    assert escape(translate("fr", "plan.refused")) in page.text
    expected = translate("fr", "plan.violation.skill", card=cards["ASM"], worker="B2")
    assert escape(expected) in page.text
    assert escape(translate("fr", "plan.pending")) not in page.text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Plan).count() == 0


def test_owner_changes_an_assignment(client: TestClient, script: Script) -> None:
    cards = _cards(client)
    script.next = [submit([(cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0)])]
    _post(client, "/plan/proposer")
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan_id = s.query(Plan).one().id
    ok = _post(
        client, f"/plan/{plan_id}/affectation", f"card_id={cards['FIN']}&worker_code=A1&position=1"
    )
    assert ok.status_code == 303  # type: ignore[attr-defined]
    bad = _post(
        client, f"/plan/{plan_id}/affectation", f"card_id={cards['ASM']}&worker_code=B2&position=0"
    )
    assert bad.status_code == 422  # type: ignore[attr-defined]


def test_model_down_offers_the_manual_plan(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    response = _post(client, "/plan/proposer")
    assert response.headers["location"] == "/plan?erreur=unavailable"  # type: ignore[attr-defined]
    page = client.get("/plan?erreur=unavailable").text
    assert escape(translate("fr", "plan.error.unavailable")) in page
    assert 'href="/plan/manuel"' in page

    cards = _cards(client)
    manual = client.get("/plan/manuel")
    assert manual.status_code == 200
    body = (
        f"card_id={cards['ASM']}&worker_code=A1&position=0"
        f"&card_id={cards['FIN']}&worker_code=B2&position=0"
    )
    assert _post(client, "/plan/manuel", body).status_code == 303  # type: ignore[attr-defined]
    forgotten = (
        f"card_id={cards['ASM']}&worker_code=A1&position=0"
        f"&card_id={cards['FIN']}&worker_code=&position=0"
    )
    refused = client.post("/plan/manuel", content=forgotten, headers=FORM)
    assert refused.status_code == 422


def test_client_creation_failure_is_handled() -> None:
    def broken() -> FakeClient:
        raise RuntimeError("no credentials")

    app = create_app(database_url="sqlite://", agent_client=broken)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        response = c.post("/plan/proposer", content="", headers=FORM)
        assert response.headers["location"] == "/plan?erreur=unavailable"


def test_real_client_without_key_offers_the_manual_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    """Démo sans fichier `.env` (tâche 1.9) : le SDK crée le client sans clé puis échoue
    à l'appel avec une `TypeError` ; l'écran doit proposer le repli manuel, pas une 500.
    Hermétique : le SDK est remplacé par un client sans aucun identifiant, quel que soit
    le poste (variables, profil sur disque) ; aucun appel au modèle n'est possible."""
    import anthropic

    class NoCredentials:
        api_key = None
        auth_token = None
        credentials = None

        @property
        def messages(self) -> object:
            raise AssertionError("le vrai modèle ne doit jamais être appelé")

    monkeypatch.setattr(anthropic, "Anthropic", NoCredentials)
    app = create_app(database_url="sqlite://")
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        response = c.post("/plan/proposer", content="", headers=FORM)
        assert response.status_code == 303
        assert response.headers["location"] == "/plan?erreur=unavailable"


def test_skills_screen(client: TestClient) -> None:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        b2 = s.query(Worker).filter_by(code="B2").one()
        asm = s.query(Operation).filter_by(code="ASM").one()
        b2_id, asm_id = b2.id, asm.id
    assert client.get(f"/ouvrieres/{b2_id}/competences").status_code == 200
    ok = _post(client, f"/ouvrieres/{b2_id}/competences", f"operation_id={asm_id}")
    assert ok.status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        b2 = s.get(Worker, b2_id)
        assert b2 is not None and b2.can_cut is False
    bad = _post(client, f"/ouvrieres/{b2_id}/competences", "operation_id=999")
    assert bad.status_code == 422  # type: ignore[attr-defined]
    assert client.get("/ouvrieres/999/competences").status_code == 404


def test_unknown_or_non_pending_plan_is_404(client: TestClient) -> None:
    assert _post(client, "/plan/42/valider").status_code == 404  # type: ignore[attr-defined]


def test_plan_no_longer_valid_is_withdrawn_at_validation(
    client: TestClient, script: Script
) -> None:
    cards = _cards(client)
    script.next = [submit([(cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0)])]
    _post(client, "/plan/proposer")
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan_id = s.query(Plan).one().id
        punch(s, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
        s.commit()
    response = _post(client, f"/plan/{plan_id}/valider")
    assert response.status_code == 422  # type: ignore[attr-defined]
    text = response.text  # type: ignore[attr-defined]
    assert escape(translate("fr", "plan.refused")) in text
    assert escape(translate("fr", "plan.pending")) not in text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Plan, plan_id).status is PlanStatus.REJECTED  # type: ignore[union-attr]


def test_manual_plan_auto_ranks_and_justified_blank(client: TestClient) -> None:
    cards = _cards(client)
    body = (
        f"card_id={cards['ASM']}&worker_code=A1&position="
        f"&card_id={cards['FIN']}&worker_code=A1&position="
    )
    assert _post(client, "/plan/manuel", body).status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one()
        assert sorted(a.position for a in plan.assignments) == [0, 1]
    unreadable = client.post(
        "/plan/manuel", content=f"card_id={cards['ASM']}&worker_code=A1&position=x", headers=FORM
    )
    assert unreadable.status_code == 422
    assert escape(translate("fr", "plan.error.unreadable")) in unreadable.text
