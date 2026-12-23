"""Imprévus et plan par le chat (tâche 3.5, ADR 0025) : mêmes vérifications que les écrans."""

import asyncio
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    Event,
    Incident,
    IncidentStatus,
    Plan,
    PlanStatus,
    ProductionOrder,
    PunchKind,
    Worker,
)
from atelier.orders import create_order, launch_order
from atelier.planning.service import set_skills
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from tests.fake_anthropic import FakeClient, Response, connection_error, submit
from tests.owner import login_owner
from tests.test_chat import FORM, HTMX, ORDER, T0, Script, _seed, act, count, db, say, send, use

TEXT = "A1 part à 15 h et ne revient pas aujourd'hui."
ALERT = "délai impossible"
GOOD = [(1, "A1", 0)]  # carte 1 : la coupe de l'ordre lancé


class Scripts(Script):
    """Un client par demande : d'abord le message, puis le plan."""

    def __init__(self) -> None:
        super().__init__()
        self.plans: list[Response | Exception] = []
        self.outside_loop: list[bool] = []

    def __call__(self) -> FakeClient:
        if not self.next and self.plans:
            self.next = [self.plans.pop(0)]
        client = super().__call__()
        self.next = []
        create = client.messages.create

        def observed(**kwargs: Any) -> Response:
            try:
                asyncio.get_running_loop()
                self.outside_loop.append(False)
            except RuntimeError:
                self.outside_loop.append(True)
            return create(**kwargs)

        client.messages.create = observed  # type: ignore[method-assign]
        return client


@pytest.fixture
def script() -> Scripts:
    return Scripts()


@pytest.fixture
def client(script: Scripts) -> Iterator[TestClient]:
    shop = FakeShop({"H-S": "active"})
    app = create_app(
        database_url="sqlite://",
        shop=shop,
        clock=lambda: T0 + timedelta(hours=2),
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _seed(s)
        cutter = s.query(Worker).filter_by(code="A1").one()
        set_skills(s, cutter, {1}, can_cut=True, actor="owner")
        article = s.get(Article, 1)
        order = create_order(s, shop, article, {"H-S": 5}, date(2027, 1, 20), actor="owner")
        launch_order(s, order, actor="owner")
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def ask_plan(
    client: TestClient, script: Scripts, *plans: Response | Exception, incident: int | None = None
) -> None:
    """Sans imprévu, le code construit le plan ; `plans` ne sert qu'avec un imprévu."""
    script.next = [use("request_plan", {"incident_id": incident}), say("Je demande le plan.")]
    script.plans = list(plans)
    send(client, "Refais le plan", "/plan")


def plan_with_alert(client: TestClient, script: Scripts) -> None:
    """Plan reconnaissable à son alerte : échéance passée, délai impossible."""
    with db(client) as s:
        s.get(ProductionOrder, 1).due_date = date(2027, 1, 1)
        s.commit()
    ask_plan(client, script)
    assert ALERT in client.get("/ordres").text


def report(client: TestClient, script: Scripts, text: str = TEXT) -> None:
    script.next = [use("propose_incident", {"description": text}), say("Vérifiez la carte.")]
    send(client, "A1 part plus tôt")


def html(key: str, **params: object) -> str:
    return str(escape(translate("fr", key, **params)))


def tool_result(script: Scripts) -> dict[str, Any]:
    (result,) = script.last.messages.calls[1]["messages"][-1]["content"]
    return dict(result)


# Plan --------------------------------------------------------------------------------------
def test_plan_is_asked_then_validated_from_the_chat(client: TestClient, script: Scripts) -> None:
    ask_plan(client, script)
    assert len(script.clients) == 1  # le message seulement : aucun appel pour le plan
    assert 'action="/chat/cartes/1/confirmer"' in client.get("/ordres").text
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.PROPOSED
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.VALIDATED
        assert s.get(ChatCard, 1).status is ChatCardStatus.CONFIRMED
        kinds = [e.kind for e in s.query(Event).filter_by(entity="plan")]
    assert kinds == ["plan.decision", "plan.proposed", "plan.validated"]


def test_only_real_changes_are_marked(client: TestClient, script: Scripts) -> None:
    mark = html("chat.card.plan_changed") + "</strong>"
    ask_plan(client, script)
    assert mark not in client.get("/ordres").text  # aucun plan suivi : tout est nouveau
    act(client, "/chat/cartes/1/confirmer")
    ask_plan(client, script)
    assert mark not in client.get("/ordres").text
    with db(client) as s:
        worker = create_worker(s, "B2", "Zohra", actor="owner")
        set_skills(s, worker, set(), can_cut=True, actor="owner")
        punch(s, "B2", PunchKind.ARRIVAL, at=T0)
        punch(s, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
        s.commit()
    ask_plan(client, script)  # A1 partie : la carte passe à B2
    assert mark in client.get("/ordres").text


def test_refused_plan_is_never_shown(client: TestClient, script: Scripts) -> None:
    report(client, script)
    script.plans = [submit([(1, "ZZ", 0)], alerts=["Secret du plan refusé"])]
    act(client, "/chat/cartes/1/confirmer")
    for path in ("/assistant", "/plan", "/ordres"):
        page = client.get(path).text
        assert "Secret du plan refusé" not in page, path
        assert html("plan.violation.unknown_worker", card=1, worker="ZZ") in page
    assert count(client, Plan) == 0 and count(client, ChatCard) == 1  # l'imprévu seul
    script.next = [say("D'accord")]
    send(client, "Et alors ?")
    assert "Secret" not in script.last.messages.sent_text()


def test_plan_is_checked_again_when_confirmed(client: TestClient, script: Scripts) -> None:
    plan_with_alert(client, script)
    with db(client) as s:
        punch(s, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
        s.commit()
    act(client, "/chat/cartes/1/confirmer")
    page = client.get("/assistant").text
    assert html("plan.violation.absent", card=1, worker="A1") in page
    assert ALERT not in page and "/chat/cartes/1/confirmer" not in page
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.REJECTED
        assert s.get(ChatCard, 1).status is ChatCardStatus.INVALID


def test_refusing_the_card_refuses_the_plan(client: TestClient, script: Scripts) -> None:
    plan_with_alert(client, script)
    act(client, "/chat/cartes/1/refuser")
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.REJECTED
    assert ALERT not in client.get("/assistant").text


@pytest.mark.parametrize("card_action", ["confirmer", "refuser"])
@pytest.mark.parametrize(
    ("action", "wanted"), [("valider", PlanStatus.VALIDATED), ("refuser", PlanStatus.REJECTED)]
)
def test_plan_decided_on_its_screen_is_not_decided_again(
    client: TestClient, script: Scripts, action: str, wanted: PlanStatus, card_action: str
) -> None:
    plan_with_alert(client, script)
    client.post(f"/plan/1/{action}")
    page = client.get("/assistant").text
    assert "/chat/cartes/1/confirmer" not in page and ALERT not in page
    act(client, f"/chat/cartes/1/{card_action}")
    with db(client) as s:
        assert s.get(Plan, 1).status is wanted


def test_waiting_plan_can_be_brought_into_the_chat(client: TestClient, script: Scripts) -> None:
    client.post("/plan/proposer")  # comme un plan demandé automatiquement
    script.next = [use("propose_waiting_plan"), say("Voici le plan qui attend.")]
    send(client, "Montre-moi le plan à valider")
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.VALIDATED


def test_no_waiting_plan_goes_back_to_the_agent(client: TestClient, script: Scripts) -> None:
    script.next = [use("propose_waiting_plan"), say("Aucun plan n'attend.")]
    send(client, "Valide le plan")
    assert tool_result(script)["is_error"] and count(client, ChatCard) == 0


def test_model_down_during_the_plan_is_said(client: TestClient, script: Scripts) -> None:
    report(client, script)
    script.plans = [connection_error()]
    act(client, "/chat/cartes/1/confirmer")
    assert html("plan.error.unavailable") in client.get("/ordres").text
    assert count(client, Plan) == 0


def test_chat_outage_never_asks_for_a_plan(client: TestClient, script: Scripts) -> None:
    script.next = [use("request_plan", {"incident_id": None}), connection_error()]
    script.plans = [submit(GOOD)]
    send(client, "Refais le plan")
    assert len(script.clients) == 1 and count(client, Plan) == 0


def test_one_proposal_per_answer_counts_the_plan(client: TestClient, script: Scripts) -> None:
    script.next = [
        use("request_plan", {"incident_id": None}),
        use("propose_order", ORDER),
        say("Je demande d'abord le plan."),
    ]
    script.plans = [submit(GOOD)]
    send(client, "Un plan et un ordre")
    with db(client) as s:
        assert [c.kind for c in s.query(ChatCard)] == [ChatCardKind.PLAN]


def test_plan_screen_is_reloaded_with_the_new_plan(client: TestClient, script: Scripts) -> None:
    script.next = [use("request_plan", {"incident_id": None}), say("Je demande.")]
    script.plans = [submit(GOOD)]
    assert send(client, "Un plan", "/plan", HTMX).headers["HX-Refresh"] == "true"
    elsewhere = act(client, "/chat/cartes/1/confirmer", "/plan/manuel", HTMX)
    assert "HX-Refresh" not in elsewhere.headers  # saisie en cours gardée


# Imprévus ------------------------------------------------------------------------------------
def test_incident_is_saved_only_once_confirmed_then_planned(
    client: TestClient, script: Scripts
) -> None:
    report(client, script)
    assert count(client, Incident) == 0
    assert str(escape(TEXT)) in client.get("/assistant").text
    script.plans = [submit(GOOD)]
    act(client, "/chat/cartes/1/confirmer")
    assert TEXT in script.last.messages.sent_text()  # l'agent du plan connaît l'imprévu
    with db(client) as s:
        incident = s.query(Incident).one()
        assert incident.status is IncidentStatus.PLANNED and incident.reformulation == TEXT
        assert s.get(Event, incident.plan_event_id).payload["incident_id"] == incident.id
        assert s.get(ChatCard, 1).incident_id == incident.id
        assert s.get(Plan, 1).status is PlanStatus.PROPOSED
    page = client.get("/assistant").text
    assert 'action="/chat/cartes/2/confirmer"' in page and 'href="/imprevus/1"' in page


def test_double_click_reports_and_plans_once(client: TestClient, script: Scripts) -> None:
    report(client, script)
    script.plans = [submit(GOOD), submit(GOOD)]
    for _ in range(2):
        act(client, "/chat/cartes/1/confirmer")
    assert count(client, Incident) == 1 and count(client, Plan) == 1


def test_question_then_answer_reach_the_agent(client: TestClient, script: Scripts) -> None:
    script.next = [say("A1 revient-elle aujourd'hui ?")]
    send(client, "A1 est partie")
    assert count(client, ChatCard) == 0
    report(client, script)
    sent = script.last.messages.sent_text()
    assert "A1 revient-elle" in sent and "A1 est partie" in sent


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Amel est partie", "incident.error.name"),
        ("  ", "incident.error.empty"),
        ("a" * 1001, "chat.card.error.input"),
    ],
)
def test_incident_goes_through_the_screen_checks(
    client: TestClient, script: Scripts, text: str, key: str
) -> None:
    report(client, script, text)
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key)
    assert count(client, ChatCard) == 0


def test_name_added_before_confirmation_is_refused_and_not_sent(
    client: TestClient, script: Scripts
) -> None:
    report(client, script, "Salma, la livreuse, est en retard")
    with db(client) as s:
        create_worker(s, "C3", "Salma", actor="owner")
        s.commit()
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, Incident) == 0
    script.next = [say("Oui")]
    send(client, "Et maintenant ?")
    assert "Salma" not in script.last.messages.sent_text()


def test_plan_after_a_breakdown_still_knows_the_incident(
    client: TestClient, script: Scripts
) -> None:
    report(client, script)
    script.plans = [connection_error()]
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, Incident) == 1 and count(client, Plan) == 0
    ask_plan(client, script, submit(GOOD), incident=1)
    assert TEXT in script.last.messages.sent_text()
    assert count(client, Plan) == 1 and count(client, Incident) == 1


def test_unknown_incident_goes_back_to_the_agent(client: TestClient, script: Scripts) -> None:
    ask_plan(client, script, incident=9)
    assert tool_result(script)["is_error"] and count(client, Plan) == 0


def test_incident_waiting_for_an_answer_is_not_planned(client: TestClient, script: Scripts) -> None:
    questions = {"reformulation": "A1 part.", "questions": ["Revient-elle ?"]}
    script.next = [use("submit_incident", questions)]
    client.post("/imprevus", content="text=A1+part", headers=FORM)
    ask_plan(client, script, incident=1)
    assert tool_result(script)["content"] == translate("fr", "incident.error.unanswered")


def test_incident_form_is_the_fallback(client: TestClient, script: Scripts) -> None:
    assert '<details class="fallback">' in client.get("/imprevus").text
    script.next = [connection_error()]
    send(client, "Bonjour")
    page = client.get("/imprevus").text
    assert '<details class="fallback" open' in page and 'action="/imprevus"' in page


# Pointages libres ------------------------------------------------------------------------------
def test_model_calls_never_block_the_punches(client: TestClient, script: Scripts) -> None:
    """Chaque appel au modèle se fait dans un autre fil : le serveur répond aux pointages."""
    script.next = [use("submit_incident", {"reformulation": "A1 part.", "questions": []})]
    client.post("/imprevus", content="text=A1+part", headers=FORM)
    script.next = [submit(GOOD)]
    client.post("/imprevus/1/plan", content="answer=", headers=FORM)
    ask_plan(client, script)
    assert script.outside_loop == [True] * 4
    assert count(client, Plan) == 2
