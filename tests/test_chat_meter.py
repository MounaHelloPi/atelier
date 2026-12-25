"""Compteur de l'assistant (tâche 8.13) : tokens, contexte et outils appelés."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atelier.chat.agent import CHAT_TOOLS
from atelier.chat.meter import DayTotal, last_meter, meter_history, today_total
from atelier.clock import simulate, to_local
from atelier.i18n import load_catalog, translate
from atelier.models import Event
from tests.fake_anthropic import Response, Usage, connection_error, tool_use
from tests.owner import login_owner
from tests.test_chat import FORM, T0, Script, client, db, say, script, send, shop

__all__ = ["client", "script", "shop"]  # fixtures
NOW = T0 + timedelta(hours=2)


@pytest.fixture(autouse=True)
def _same_clock(client: TestClient) -> Any:
    """Le journal prend la même heure que l'écran."""
    simulate(lambda: NOW)
    login_owner(client)  # la session ouverte à l'heure réelle est déjà close à celle-ci
    yield


def _call(*tools: str, usage: Usage) -> Response:
    return Response(content=[tool_use(name) for name in tools], usage=usage)


def _ask(client: TestClient, script: Script) -> None:
    script.next = [
        _call(
            "list_orders",
            "list_workers",
            usage=Usage(200, 50, cache_creation_input_tokens=9000),
        ),
        Response(
            content=[{"type": "text", "text": "Rien en cours."}],
            stop_reason="end_turn",
            usage=Usage(300, 40, cache_read_input_tokens=9250),
        ),
    ]
    send(client, "Où en est-on ?")


def test_numbers_come_from_the_journal(client: TestClient, script: Script) -> None:
    _ask(client, script)
    with db(client) as s:
        meter = last_meter(s, NOW)
    assert meter.context == 300 + 9250 + 40  # le dernier appel seulement
    assert (meter.read, meter.cached, meter.written) == (200 + 9000 + 300 + 9250, 9250, 90)
    assert meter.tools == ("list_orders", "list_workers") and meter.today.tokens == meter.read + 90
    page = client.get("/assistant").text
    assert "9\u202f590" in page and "list_workers" in page
    assert translate("fr", "meter.tool.list_orders") in page


def test_only_today_is_added_up(client: TestClient, script: Script) -> None:
    _ask(client, script)
    with db(client) as s:
        assert today_total(s, NOW).tokens > 0
        assert today_total(s, NOW + timedelta(days=1)) == DayTotal()


def test_numbers_move_during_the_answer(
    client: TestClient, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Vu depuis l'écran entre deux appels au modèle, avant que rien ne soit au journal."""
    seen: list[str] = []
    from atelier.chat.tools import ChatToolbox

    run = ChatToolbox.run

    def spy(self: ChatToolbox, name: str, payload: dict[str, Any]) -> tuple[str, bool]:
        seen.append(client.get("/assistant/compteur", headers={"HX-Request": "true"}).text)
        return run(self, name, payload)

    monkeypatch.setattr(ChatToolbox, "run", spy)
    _ask(client, script)
    assert translate("fr", "meter.running") in seen[0] and "9\u202f250" in seen[0]
    after = client.get("/assistant/compteur").text
    assert translate("fr", "meter.running") not in after


def test_agent_failure_keeps_the_meter_working(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    send(client, "Bonjour")
    assert translate("fr", "meter.last") in client.get("/assistant/compteur").text


def test_old_turns_without_the_new_numbers_are_read(client: TestClient) -> None:
    with db(client) as s:
        payload = {"input_tokens": 10, "output_tokens": 5}
        s.add(Event(kind="chat.turn", entity="chat", entity_id=1, actor="agent", payload=payload))
        s.commit()
        meter = last_meter(s, NOW)
    assert (meter.read, meter.written, meter.context, meter.today.tokens) == (10, 5, 0, 15)


def test_owner_hides_the_meter(client: TestClient, script: Script) -> None:
    assert 'class="meter"' in client.get("/assistant").text
    for value, shown in (("non", False), ("oui", True)):
        answer = client.post("/parametres/compteur", content=f"compteur={value}", headers=FORM)
        assert answer.headers["location"] == "/parametres"
        assert ('class="meter"' in client.get("/assistant").text) is shown
    script.next = [say("Bonjour")]
    send(client, "Bonjour")


def test_every_tool_has_a_name(client: TestClient, script: Script) -> None:
    for tool in CHAT_TOOLS:
        assert load_catalog("fr")[f"meter.tool.{tool['name']}"]
    script.next = [_call("invented", usage=Usage()), say("Impossible.")]
    send(client, "Supprime tout")
    assert translate("fr", "meter.tool.other") in client.get("/assistant").text


@pytest.mark.parametrize("path", ["/pointage", "/grand-ecran"])
def test_no_meter_on_kiosk_screens(client: TestClient, path: str) -> None:
    assert "chat-meter" not in client.get(path).text


def test_assistant_screen_shows_meter_and_history_on_the_right(
    client: TestClient, script: Script
) -> None:
    _ask(client, script)
    page = client.get("/assistant").text
    aside = page[page.index('id="meter-aside"') :]
    assert page.count('id="chat-meter"') == 1  # dans la colonne, pas sous la conversation
    assert 'id="chat-meter"' in aside
    assert translate("fr", "meter.history") in aside
    assert to_local(NOW).strftime("%H:%M") in aside
    client.post("/parametres/compteur", content="compteur=non", headers=FORM)
    page = client.get("/assistant").text
    assert "chat-meter" not in page
    assert translate("fr", "meter.history") not in page


def test_chat_reply_refreshes_the_history(client: TestClient, script: Script) -> None:
    script.next = [say("Bonjour")]
    answer = client.post(
        "/chat", content="screen=/assistant&text=Bonjour", headers={**FORM, "HX-Request": "true"}
    )
    assert 'id="meter-aside" class="meter-aside" hx-swap-oob="true"' in answer.text


def test_history_opens_on_the_tools_called(client: TestClient, script: Script) -> None:
    """Chaque demande s'ouvre sur ses outils : ce qui a été demandé et ce qui a été répondu."""
    script.next = [
        Response(
            content=[tool_use("list_orders"), tool_use("find_skus", {"article_id": "<b>"})],
            usage=Usage(),
        ),
        say("Rien."),
    ]
    send(client, "Où en est-on ?")
    with db(client) as s:
        read, search = meter_history(s)[0].tools
    assert (read.name, read.asked, read.refused) == ("list_orders", "", False) and read.answered
    assert search.name == "find_skus" and '"article_id": "<b>"' in search.asked
    assert search.refused and search.answered == translate("fr", "chat.card.error.input")
    page = client.get("/assistant").text
    history = page[page.index('class="meter-history"') :]
    assert "2 outils" in history and "<code>find_skus</code>" in history
    assert translate("fr", "meter.call.refused") in history
    assert "&lt;b&gt;" in history and "<b>" not in history


def test_history_without_tools_does_not_open(client: TestClient, script: Script) -> None:
    script.next = [say("Bonjour")]
    send(client, "Bonjour")
    page = client.get("/assistant").text
    history = page[page.index('class="meter-history"') : page.index("</aside>")]
    assert "0 outils" in history and "<details" not in history


def test_old_turns_keep_the_names_of_their_tools(client: TestClient) -> None:
    with db(client) as s:
        payload = {"input_tokens": 10, "output_tokens": 5, "tools": ["list_orders"]}
        s.add(Event(kind="chat.turn", entity="chat", entity_id=1, actor="agent", payload=payload))
        s.commit()
        assert [call.name for call in meter_history(s)[0].tools] == ["list_orders"]
    page = client.get("/assistant").text
    assert "1 outil<" in page and translate("fr", "meter.call.no_answer") in page


# 200 et 300 tokens lus à 2 $ le million, 9 000 écrits en cache à 2,50 $, 9 250 relus à 0,10 $,
# 90 écrits à 10 $ : tarif de claude-sonnet-5-5.
ASKED = (500 * 2 + 9000 * 2.5 + 9250 * 0.1 + 90 * 10) / 1_000_000


def test_cost_of_the_request_the_day_and_the_history(client: TestClient, script: Script) -> None:
    _ask(client, script)
    _ask(client, script)
    with db(client) as s:
        meter, history = last_meter(s, NOW), meter_history(s)
    assert meter.cost == pytest.approx(ASKED)
    assert meter.today.cost == pytest.approx(2 * ASKED)
    assert [turn.cost for turn in history] == [pytest.approx(ASKED)] * 2
    page = client.get("/assistant").text
    assert translate("fr", "meter.cost") in page
    assert "0,025\u00a0$" in page and "0,051\u00a0$" in page
    history_html = page[page.index('class="meter-history"') :]
    assert history_html.count(translate("fr", "meter.history_cost", amount="0,025\u00a0$")) == 2
    client.post("/parametres/compteur", content="compteur=non", headers=FORM)
    page = client.get("/assistant").text
    assert translate("fr", "meter.cost") not in page and "0,025" not in page


def _record(client: TestClient, **payload: Any) -> None:
    payload = {"input_tokens": 1000, "output_tokens": 100, **payload}
    with db(client) as s:
        s.add(Event(kind="chat.turn", entity="chat", entity_id=1, actor="agent", payload=payload))
        s.commit()


def test_unknown_price_is_said_not_zero(client: TestClient) -> None:
    _record(client, model="claude-sonnet-5-5")
    _record(client, model="modele-inconnu")
    with db(client) as s:
        meter = last_meter(s, NOW)
        assert [turn.cost for turn in meter_history(s)] == [None, pytest.approx(0.003)]
    assert (meter.cost, meter.today.cost) == (None, None)
    page = client.get("/assistant").text
    assert page.count(translate("fr", "meter.cost_unknown")) == 3


def test_failed_request_costs_nothing(client: TestClient) -> None:
    _record(client, model="modele-inconnu", input_tokens=0, output_tokens=0)
    with db(client) as s:
        assert last_meter(s, NOW).today.cost == 0
