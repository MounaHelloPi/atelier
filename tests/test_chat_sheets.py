"""Opérations, articles et fiches techniques par le chat (tâche 3.6, ADR 0025) : mêmes règles de
confirmation que les autres cartes, mêmes fonctions que les écrans."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Article, ChatCard, ChatCardStatus, Event, Operation, TechSheet
from atelier.orders import create_operation
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner
from tests.test_chat import T0, Script, _seed, act, count, db, say, send, use

SHEET = {
    "article_id": 1,
    "instructions": None,
    "steps": [
        {"operation": "ASM", "seconds_per_piece": 300},
        {"operation": "FIN", "seconds_per_piece": 120},
    ],
}


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script) -> Iterator[TestClient]:
    app = create_app(
        database_url=database_url(),
        shop=FakeShop({}),
        clock=lambda: T0 + timedelta(hours=2),
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _seed(s)  # ASM, Hoodie (fiche « Voir avec Amel »), Robe Amel, ouvrière A1 Amel
        s.add(Operation(code="FIN", name="Finition"))
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def propose(client: TestClient, script: Script, tool: str, payload: dict[str, Any]) -> None:
    script.next = [use(tool, payload), say("Vérifiez la carte.")]
    send(client, "Prépare la carte")


def tool_result(script: Script) -> dict[str, Any]:
    return script.last.messages.calls[1]["messages"][-1]["content"][0]  # type: ignore[no-any-return]


def shown(client: TestClient, key: str, **params: Any) -> bool:
    return str(escape(translate("fr", key, **params))) in client.get("/assistant").text


# Opérations ---------------------------------------------------------------------------------
def test_operation_waits_for_confirmation(client: TestClient, script: Script) -> None:
    propose(client, script, "propose_operation", {"code": " rep ", "name": " Repassage "})
    assert shown(client, "chat.card.operation", name="REP Repassage")
    assert count(client, Operation) == 2
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        assert s.query(Operation).filter_by(code="REP").one().name == "Repassage"
        assert s.query(Event).filter_by(kind="operation.created", actor="owner").count() == 1
    assert 'href="/operations"' in client.get("/assistant").text


@pytest.mark.parametrize(
    ("payload", "key", "params"),
    [
        ({"code": "asm", "name": "Autre"}, "chat.card.error.operation_exists", {"code": "ASM"}),
        ({"code": "REP", "name": "Repassage Amel"}, "chat.card.error.name", {}),
        ({"code": " ", "name": "Repassage"}, "chat.card.error.input", {}),
    ],
)
def test_wrong_operation_goes_back_to_the_agent(
    client: TestClient, script: Script, payload: dict[str, Any], key: str, params: dict[str, Any]
) -> None:
    propose(client, script, "propose_operation", payload)
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    assert count(client, ChatCard) == 0


def test_operation_checked_again_when_confirmed(client: TestClient, script: Script) -> None:
    propose(client, script, "propose_operation", {"code": "REP", "name": "Repassage"})
    with db(client) as s:  # créée entre-temps à l'écran Opérations
        create_operation(s, "REP", "Repassage", actor="owner")
        s.commit()
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        card = s.get(ChatCard, 1)
        assert card.status is ChatCardStatus.INVALID
        assert card.error["key"] == "chat.card.error.operation_exists"
        assert s.query(Operation).filter_by(code="REP").count() == 1


# Articles -----------------------------------------------------------------------------------
def test_article_created_after_confirmation(client: TestClient, script: Script) -> None:
    propose(client, script, "propose_article", {"name": "Robe longue"})
    assert shown(client, "chat.card.article", name="Robe longue")
    assert count(client, Article) == 2
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        assert s.query(Article).filter_by(name="Robe longue").count() == 1
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, Article) == 3  # double clic : un seul article


def test_article_with_a_first_name_is_refused(client: TestClient, script: Script) -> None:
    propose(client, script, "propose_article", {"name": "Veste Amel"})
    assert tool_result(script)["content"] == translate("fr", "chat.card.error.name")
    assert count(client, ChatCard) == 0


# Fiches techniques --------------------------------------------------------------------------
def test_sheet_replaces_the_steps_and_keeps_the_instructions(
    client: TestClient, script: Script
) -> None:
    propose(client, script, "propose_sheet", SHEET)
    assert shown(client, "chat.card.sheet", article="Hoodie")
    assert shown(client, "chat.card.sheet_step", operation="Finition", minutes="2")
    assert shown(client, "chat.card.sheet_replaces")
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        sheet = s.query(TechSheet).filter_by(article_id=1).one()
        assert [(x.operation.code, x.estimated_seconds_per_piece) for x in sheet.steps] == [
            ("ASM", 300),
            ("FIN", 120),
        ]
        assert sheet.instructions == "Voir avec Amel"
    assert 'href="/articles/1/fiche"' in client.get("/assistant").text


def test_new_sheet_with_instructions(client: TestClient, script: Script) -> None:
    with db(client) as s:
        article_id = s.query(Article).filter_by(name="Robe Amel").one().id
    payload = {**SHEET, "article_id": article_id, "instructions": "Ourlet de 2 cm."}
    propose(client, script, "propose_sheet", payload)
    assert not shown(client, "chat.card.sheet_replaces")
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        assert s.query(TechSheet).filter_by(article_id=article_id).one().instructions == (
            "Ourlet de 2 cm."
        )


@pytest.mark.parametrize(
    ("changes", "key", "params"),
    [
        ({"article_id": 99}, "form.error.article", {}),
        (
            {"steps": [{"operation": "BRODE", "seconds_per_piece": 60}]},
            "chat.card.error.operation",
            {"codes": "BRODE"},
        ),
        (
            {"steps": [{"operation": "ASM", "seconds_per_piece": 60}] * 2},
            "form.error.steps",
            {},
        ),
        ({"steps": []}, "chat.card.error.input", {}),
        ({"steps": [{"operation": "ASM", "seconds_per_piece": 0}]}, "chat.card.error.input", {}),
        ({"instructions": "Demander à Amel"}, "chat.card.error.name", {}),
    ],
)
def test_wrong_sheet_goes_back_to_the_agent(
    client: TestClient, script: Script, changes: dict[str, Any], key: str, params: dict[str, Any]
) -> None:
    propose(client, script, "propose_sheet", {**SHEET, **changes})
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    assert count(client, ChatCard) == 0
