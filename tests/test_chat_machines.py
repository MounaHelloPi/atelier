"""L'assistant et les machines (tâche 8.21, ADR 0056) : lire, placer, noter une panne, annuler."""

import json
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atelier.board import without_task
from atelier.db import create_all
from atelier.i18n import translate
from atelier.machines import add_machine, place_worker, set_down
from atelier.main import create_app
from atelier.models import Card, CardStatus, ChatCard, ChatCardStatus, Event, Machine, PunchKind
from atelier.planning.service import current_plan, plan_by_code, validate_plan
from atelier.punching import card_duration_seconds, current_card, find_worker, punch
from tests.database import database_url
from tests.owner import login_owner
from tests.test_blockages import NOW, T0
from tests.test_chat import Script, count, db, say, send, use
from tests.test_chat_changes import confirm, followed, propose, rows, undo
from tests.test_machine_workers import workshop

FIRST, SECOND, FIN, FIN2 = 1, 2, 3, 4  # machines : deux assembleuses, deux de finition


class Clock:
    now = NOW + timedelta(minutes=30)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script, clock: Clock) -> Iterator[TestClient]:
    """A1 assemble sur la première machine, lot commencé ; B2 finit. Un plan est suivi."""
    app = create_app(
        database_url=database_url(),
        clock=lambda: clock.now,
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        ids = workshop(s)
        place_worker(s, s.get_one(Machine, FIRST), find_worker(s, "A1"), actor="owner")
        plan = plan_by_code(s, at=NOW, min_batches=5, actor="owner").plan
        assert plan is not None
        validate_plan(s, plan, at=NOW, min_batches=5, actor="owner")
        punch(s, "A1", PunchKind.CARD_START, at=NOW, card_id=ids["ASM1"])
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        c.ids = ids  # type: ignore[attr-defined]
        yield c


# Dans `on`, un code : l'assistant, lui, écrit le prénom.
NAMES = {"A1": "Prénomsecret", "B2": "Autresecret"}


def down(machine: int = FIRST, *, replan: bool = False) -> dict[str, Any]:
    return {"type": "machine", "machine_id": machine, "down": True, "replan": replan}


def runs(machine: int = FIRST) -> dict[str, Any]:
    return {"type": "machine", "machine_id": machine, "down": False, "replan": False}


def on(machine: int, code: str | None) -> dict[str, Any]:
    return {"type": "placement", "machine_id": machine, "worker": NAMES.get(code or "", code)}


def places(client: TestClient) -> dict[int, str | None]:
    with db(client) as s:
        return {m.id: m.worker.code if m.worker else None for m in s.query(Machine)}


def told(result: dict[str, Any]) -> dict[str, Any]:
    assert not result.get("is_error"), result
    return dict(json.loads(result["content"]))


def test_the_assistant_reads_the_machines_with_first_names(
    client: TestClient, script: Script
) -> None:
    with db(client) as s:
        add_machine(s, "Machine de Prénomsecret", None, actor="owner")
        s.commit()
    script.next = [use("list_machines", {}), say("Voici.")]
    send(client, "Quelles machines marchent ?")
    content = script.last.messages.calls[1]["messages"][-1]["content"][0]["content"]
    machines = {m["machine_id"]: m for m in json.loads(content)}
    assert machines[FIRST] == {
        "machine_id": FIRST,
        "name": "Assembleuse 1",
        "operation": "ASM",
        "work": "Assemblage",
        "cutting": False,
        "able_workers": [NAMES["A1"], NAMES["B2"]],
        "down": False,
        "worker": NAMES["A1"],
        "worker_today": NAMES["A1"],
    }
    assert machines[5]["work"] == "Coupe"
    assert machines[5]["cutting"] and machines[5]["name"] == "Machine de Prénomsecret"


def test_breakdown_is_simulated_then_applied_then_undone(
    client: TestClient, script: Script, clock: Clock
) -> None:
    ids, before, plan = client.ids, rows(client), followed(client)  # type: ignore[attr-defined]
    result = told(propose(client, script, down()))
    assert result["compris"] == [
        translate("fr", "chat.changes.fact.machine_down", machine="Assembleuse 1")
    ]
    assert translate("fr", "chat.changes.effect.no_task", worker=NAMES["A1"]) in result["effets"]
    assert rows(client) == before and places(client)[FIRST] == "A1"  # rien n'est écrit

    confirm(client)
    assert places(client)[FIRST] == "A1"  # l'habitude reste
    given = followed(client)[1]
    assert "A1" not in given.values()  # rien ne lui est redonné tout seul
    assert ids["ASM1"] not in given
    with db(client) as s:
        card = s.get_one(Card, ids["ASM1"])
        assert card.status is CardStatus.TODO and card_duration_seconds(s, card) == 30 * 60
        assert "A1" in {w.code for w in without_task(s, clock.now)}

    undo(client)
    assert places(client)[FIRST] == "A1" and followed(client) == plan
    with db(client) as s:
        assert s.get_one(ChatCard, 1).status is ChatCardStatus.UNDONE
        assert s.get_one(Machine, FIRST).down_since is None
        running = current_card(s, find_worker(s, "A1"))
        assert running is not None and running.id == ids["ASM1"]


def test_a_lot_paused_by_an_exit_comes_back_with_the_undo(
    client: TestClient, script: Script, clock: Clock
) -> None:
    card_id = client.ids["ASM1"]  # type: ignore[attr-defined]
    with db(client) as s:
        punch(s, "A1", PunchKind.EXIT, at=clock.now)
        s.commit()
    propose(client, script, down())
    confirm(client)
    with db(client) as s:
        assert s.get_one(Card, card_id).status is CardStatus.TODO
    undo(client)
    with db(client) as s:
        assert s.get_one(Card, card_id).status is CardStatus.PAUSED
    assert places(client)[FIRST] == "A1"


def test_undo_is_refused_once_someone_took_the_lot(
    client: TestClient, script: Script, clock: Clock
) -> None:
    propose(client, script, down())
    confirm(client)
    with db(client) as s:
        punch(s, "B2", PunchKind.CARD_START, at=clock.now, card_id=client.ids["ASM1"])  # type: ignore[attr-defined]
        s.commit()
    undo(client)
    with db(client) as s:
        assert s.get_one(ChatCard, 1).status is ChatCardStatus.CONFIRMED
        assert s.get_one(Machine, FIRST).down_since is not None
        card = current_card(s, find_worker(s, "B2"))
        assert card is not None and card.id == client.ids["ASM1"]  # type: ignore[attr-defined]


def test_breakdown_with_a_new_plan_when_she_asks(client: TestClient, script: Script) -> None:
    result = told(propose(client, script, down(replan=True)))
    idle = translate("fr", "chat.changes.effect.no_task", worker=NAMES["A1"])
    assert idle not in result["effets"]
    confirm(client)
    assert set(client.ids[k] for k in ("ASM1", "ASM2")) <= followed(client)[1].keys()  # type: ignore[attr-defined]


def test_breakdown_and_other_machine_in_one_sentence(client: TestClient, script: Script) -> None:
    """« L'assembleuse 1 est en panne, mets A1 sur la 2 » : dit dans les deux sens."""
    told(propose(client, script, on(SECOND, "A1"), down()))
    confirm(client)
    assert places(client) == {FIRST: None, SECOND: "A1", FIN: None, FIN2: None}
    plan = followed(client)
    assert plan[1][client.ids["ASM1"]] == "A1"  # type: ignore[attr-defined]
    undo(client)
    assert places(client) == {FIRST: "A1", SECOND: None, FIN: None, FIN2: None}
    with db(client) as s:
        assert current_card(s, find_worker(s, "A1")) is not None


def test_placement_moves_and_replaces_then_comes_back(client: TestClient, script: Script) -> None:
    with db(client) as s:
        place_worker(s, s.get_one(Machine, FIN), find_worker(s, "B2"), actor="owner")
        s.commit()
    result = told(propose(client, script, on(FIN, "A1")))
    assert (
        translate("fr", "chat.changes.effect.off_machine", worker=NAMES["B2"], machine="Fin")
        in (result["effets"])
    )
    confirm(client)
    assert places(client) == {FIRST: None, SECOND: None, FIN: "A1", FIN2: None}
    undo(client)
    assert places(client) == {FIRST: "A1", SECOND: None, FIN: "B2", FIN2: None}


def test_repaired_machine_then_worker(client: TestClient, script: Script) -> None:
    with db(client) as s:
        set_down(s, s.get_one(Machine, SECOND), at=T0, actor="owner")
        s.commit()
    told(propose(client, script, on(SECOND, "B2"), runs(SECOND)))
    confirm(client)
    assert places(client)[SECOND] == "B2"
    undo(client)
    with db(client) as s:
        assert s.get_one(Machine, SECOND).down_since == T0
    assert places(client)[SECOND] is None


@pytest.mark.parametrize(
    ("changes", "key", "params"),
    [
        ([down(99)], "chat.changes.error.machine", {}),
        ([runs()], "chat.changes.error.machine_unchanged", {"machine": "Assembleuse 1"}),
        ([on(FIRST, "A1")], "chat.changes.error.machine_unchanged", {"machine": "Assembleuse 1"}),
        ([on(SECOND, "Lina")], "chat.card.error.unknown_worker", {"worker": "Lina"}),
        ([down(), runs()], "chat.changes.error.twice", {}),
        ([on(SECOND, NAMES["B2"].upper()), on(FIN, "B2")], "chat.changes.error.twice", {}),
        ([down(SECOND), on(SECOND, "B2")], "machine.error.down", {}),
    ],
)
def test_refused_machine_changes(
    client: TestClient,
    script: Script,
    changes: list[dict[str, Any]],
    key: str,
    params: dict[str, object],
) -> None:
    before = rows(client)
    result = propose(client, script, *changes)
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    assert count(client, ChatCard) == 0 and rows(client) == before


def test_the_assistant_cannot_add_or_remove_a_machine(client: TestClient, script: Script) -> None:
    for change in ({"type": "machine_add", "name": "X"}, {**down(), "at": "2027-01-04T07:00"}):
        assert propose(client, script, change)["is_error"]


def test_breakdown_noted_by_form_is_told_to_the_assistant(
    client: TestClient, script: Script
) -> None:
    script.next = [say("Bonjour.")]
    send(client, "Bonjour")
    assert client.post(f"/machines/{FIRST}/panne").status_code == 303
    script.next = [say("D'accord.")]
    send(client, "Et maintenant ?")
    context = str(script.last.messages.calls[0]["messages"][-1]["content"])
    assert "machine 1 (Assembleuse 1) : en panne, Prénomsecret n'y travaille plus" in context


def test_every_machine_change_is_in_the_journal(client: TestClient, script: Script) -> None:
    propose(client, script, down())
    confirm(client)
    with db(client) as s:
        kinds = {e.kind for e in s.query(Event)}
        assert {"machine.down", "plan.released", "changes.applied"} <= kinds
        assert current_plan(s) is not None
