"""Compétences d'une ouvrière par le chat (tâche 3.6, ADR 0025) : mêmes règles de confirmation
que les autres cartes, même enregistrement que l'écran des compétences."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.chat.tools import SkillsDraft
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import ChatCard, ChatCardStatus, Event, Operation, Skill, Worker
from atelier.planning.service import set_skills
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner
from tests.test_chat import T0, Script, _seed, act, count, db, say, send, use

FIN = {"worker": "Amel", "add_operations": ["FIN"], "remove_operations": [], "can_cut": None}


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
        _seed(s)  # ASM « Assemblage », ouvrière A1
        s.add(Operation(code="FIN", name="Finition"))
        worker = s.query(Worker).filter_by(code="A1").one()
        set_skills(s, worker, {_op(s, "ASM")}, can_cut=False, actor="owner")
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _op(s: Any, code: str) -> int:
    return int(s.query(Operation).filter_by(code=code).one().id)


def skills(client: TestClient) -> tuple[set[str], bool]:
    with db(client) as s:
        worker = s.query(Worker).filter_by(code="A1").one()
        codes = {
            s.get(Operation, k.operation_id).code
            for k in s.query(Skill).filter_by(worker_id=worker.id)
        }
        return codes, worker.can_cut


def propose(client: TestClient, script: Script, **changes: Any) -> Any:
    script.next = [use("propose_skills", {**FIN, **changes}), say("Vérifiez la carte.")]
    return send(client, "Amel sait maintenant faire la finition")


def tool_result(script: Script) -> dict[str, Any]:
    return script.last.messages.calls[1]["messages"][-1]["content"][0]  # type: ignore[no-any-return]


def test_nothing_changes_before_confirmation(client: TestClient, script: Script) -> None:
    propose(client, script)
    assert skills(client) == ({"ASM"}, False)
    page = client.get("/assistant").text
    assert escape(translate("fr", "chat.card.skills", worker="Amel")) in page
    assert escape(translate("fr", "chat.card.skills_added", operations="Finition")) in page
    assert escape(translate("fr", "chat.card.confirm.skills")) in page


def test_confirmation_saves_like_the_skills_screen(client: TestClient, script: Script) -> None:
    propose(client, script, can_cut=True)
    act(client, "/chat/cartes/1/confirmer")
    assert skills(client) == ({"ASM", "FIN"}, True)
    with db(client) as s:
        assert s.get(ChatCard, 1).status is ChatCardStatus.CONFIRMED
        event = s.query(Event).filter_by(kind="worker.skills_set").order_by(Event.id).all()[-1]
        assert (event.actor, event.payload["can_cut"]) == ("owner", True)
    page = client.get("/assistant").text
    assert 'href="/ouvrieres?ouverte=1#ouvriere-1"' in page


def test_confirming_twice_saves_once(client: TestClient, script: Script) -> None:
    propose(client, script)
    act(client, "/chat/cartes/1/confirmer")
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        assert s.query(Event).filter_by(kind="worker.skills_set").count() == 2  # graine + carte


def test_removing_a_skill(client: TestClient, script: Script) -> None:
    propose(client, script, add_operations=[], remove_operations=["ASM"], can_cut=True)
    page = client.get("/assistant").text
    assert escape(translate("fr", "chat.card.skills_removed", operations="Assemblage")) in page
    act(client, "/chat/cartes/1/confirmer")
    assert skills(client) == (set(), True)


def test_refused_card_changes_nothing(client: TestClient, script: Script) -> None:
    propose(client, script)
    act(client, "/chat/cartes/1/refuser")
    assert skills(client) == ({"ASM"}, False)


@pytest.mark.parametrize(
    ("changes", "key", "params"),
    [
        ({"add_operations": ["BRODE"]}, "chat.card.error.operation", {"codes": "BRODE"}),
        ({"worker": "Zohra"}, "chat.card.error.unknown_worker", {"worker": "Zohra"}),
        ({"add_operations": ["ASM"]}, "chat.card.error.skills_unchanged", {}),
        ({"add_operations": [], "can_cut": False}, "chat.card.error.skills_unchanged", {}),
        ({"remove_operations": ["FIN"]}, "chat.card.error.input", {}),
    ],
)
def test_wrong_proposal_goes_back_to_the_agent(
    client: TestClient, script: Script, changes: dict[str, Any], key: str, params: dict[str, Any]
) -> None:
    propose(client, script, **changes)
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    assert count(client, ChatCard) == 0


def test_two_workers_with_the_same_name_are_never_guessed(
    client: TestClient, script: Script
) -> None:
    with db(client) as s:  # base d'avant le contrôle à la création (ADR 0062)
        s.add(Worker(code="B2", first_name="amel"))
        s.commit()
    propose(client, script)
    expected = translate("fr", "chat.card.error.same_name", workers="Amel (A1), amel (B2)")
    assert tool_result(script)["content"] == expected
    propose(client, script, worker="Amel (A1)")
    assert count(client, ChatCard) == 1


def test_inactive_worker_is_refused(client: TestClient, script: Script) -> None:
    with db(client) as s:
        s.query(Worker).filter_by(code="A1").one().active = False
        s.commit()
    propose(client, script)
    assert tool_result(script)["content"] == translate("fr", "chat.card.error.worker")


def test_card_is_checked_again_when_confirmed(client: TestClient, script: Script) -> None:
    propose(client, script)
    with db(client) as s:  # entre-temps, l'écran des compétences a déjà ajouté la finition
        set_skills(
            s, s.query(Worker).filter_by(code="A1").one(), {1, 2}, can_cut=False, actor="owner"
        )
        s.commit()
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        card = s.get(ChatCard, 1)
        assert card.status is ChatCardStatus.INVALID
        assert card.error["key"] == "chat.card.error.skills_unchanged"


def test_agent_sees_operation_codes_and_first_names(client: TestClient, script: Script) -> None:
    script.next = [use("list_operations"), say("Voici les opérations.")]
    send(client, "Quelles opérations existent ?")
    result = tool_result(script)
    assert '"code": "FIN"' in result["content"] and "Finition" in result["content"]
    propose(client, script)
    script.next = [say("C'est noté.")]
    send(client, "Merci")
    sent = script.last.messages.sent_text()
    assert "Amel" in sent and "A1" not in sent


def test_draft_lists_are_sorted_and_without_duplicates() -> None:
    draft = SkillsDraft(
        worker_code=" A1 ", add_operations=["FIN", "ASM", "FIN"], remove_operations=[], can_cut=None
    )
    assert (draft.worker_code, draft.add_operations) == ("A1", ["ASM", "FIN"])
