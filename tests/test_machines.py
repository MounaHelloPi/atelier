"""Machines (tâche 8.8, ADR 0043) : une panne arrête un travail si aucune autre ne le fait."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.blockages import open_blockage
from atelier.board import build_board
from atelier.db import create_all
from atelier.i18n import translate
from atelier.machines import (
    MachineError,
    add_machine,
    machines,
    remove_machine,
    set_down,
    set_running,
    stopped_operations,
)
from atelier.main import create_app
from atelier.models import BlockageCause, Card, CardKind, Event, Machine
from atelier.planning.service import build_snapshot, manual_plan, validate_plan
from atelier.stoppages import build_stoppages
from tests.owner import login_owner
from tests.test_blockages import NOW, _plan, _workshop

FORM = {"content-type": "application/x-www-form-urlencoded"}


def text(key: str, **params: object) -> str:
    return str(escape(translate("fr", key, **params)))


@pytest.fixture
def ids(session: Session) -> dict[str, int]:
    return _workshop(session)


def _add(session: Session, name: str, operation_id: int | None) -> Machine:
    return add_machine(session, name, operation_id, actor="owner")


def _blocked(session: Session) -> set[int]:
    snapshot = build_snapshot(session, NOW, min_batches=5)
    return {c.id for c in snapshot.cards if c.blocked == "machine"}


def test_work_stops_only_when_every_machine_is_down(session: Session, ids: dict[str, int]) -> None:
    first, second = _add(session, "Finition 1", ids["FIN"]), _add(session, "F2", ids["FIN"])
    set_down(session, first, at=NOW, actor="owner")
    assert _blocked(session) == set()
    set_down(session, second, at=NOW, actor="owner")
    assert _blocked(session) == {ids["FIN1"], ids["FIN2"]}
    set_running(session, first, actor="owner")
    assert _blocked(session) == set()


def test_without_any_machine_nothing_stops(session: Session, ids: dict[str, int]) -> None:
    assert stopped_operations(session) == frozenset()
    machine = _add(session, "Piqueuse", ids["ASM"])
    set_down(session, machine, at=NOW, actor="owner")
    remove_machine(session, machine, actor="owner")
    assert _blocked(session) == set()


def test_cutting_table_stops_only_the_cutting(session: Session, ids: dict[str, int]) -> None:
    order = session.query(Card).first()
    assert order is not None
    cut = Card(order_id=order.order_id, kind=CardKind.CUTTING, quantity=20)
    session.add(cut)
    session.flush()
    set_down(session, _add(session, "Table", None), at=NOW, actor="owner")
    assert _blocked(session) == {cut.id}


def test_the_cause_of_one_batch_comes_first(session: Session, ids: dict[str, int]) -> None:
    open_blockage(session, BlockageCause.MATERIAL, at=NOW, actor="owner", card_id=ids["FIN1"])
    set_down(session, _add(session, "F1", ids["FIN"]), at=NOW, actor="owner")
    assert _blocked(session) == {ids["FIN2"]}


def test_stoppages_name_the_work_once(session: Session, ids: dict[str, int]) -> None:
    set_down(session, _add(session, "F1", ids["FIN"]), at=NOW, actor="owner")
    (row,) = build_stoppages(session, NOW).rows
    assert (row.cause, row.operation, row.cards, row.blockage_id) == (
        "machine",
        "Finition",
        2,
        None,
    )
    open_blockage(session, BlockageCause.OTHER, at=NOW, actor="owner", operation_id=ids["FIN"])
    (row,) = build_stoppages(session, NOW).rows
    assert row.cause == "other"


def test_the_wall_board_skips_the_stopped_work(session: Session, ids: dict[str, int]) -> None:
    order = [ids["ASM1"], ids["FIN1"], ids["ASM2"], ids["FIN2"]]
    plan = manual_plan(session, _plan(order), at=NOW, actor="owner", min_batches=5)
    validate_plan(session, plan, at=NOW, actor="owner", min_batches=5)
    set_down(session, _add(session, "A1", ids["ASM"]), at=NOW, actor="owner")
    shown = [r.next.card_id if r.next else None for r in build_board(session, NOW)]
    assert ids["ASM1"] not in shown and ids["ASM2"] not in shown


@pytest.mark.parametrize(
    ("name", "operation", "key"),
    [
        ("  ", None, "machine.error.name"),
        ("x" * 101, None, "machine.error.name"),
        ("piqueuse  1", None, "machine.error.already"),
        ("Autre", 999, "machine.error.operation"),
    ],
)
def test_refused_machines(session: Session, name: str, operation: int | None, key: str) -> None:
    _add(session, "Piqueuse 1", None)
    with pytest.raises(MachineError) as err:
        _add(session, name, operation)
    assert err.value.key == key


def test_every_change_is_in_the_journal_once(session: Session) -> None:
    machine = _add(session, "Piqueuse", None)
    for _ in range(2):
        set_down(session, machine, at=NOW, actor="owner")
    for _ in range(2):
        set_running(session, machine, actor="owner")
    remove_machine(session, machine, actor="owner")
    kinds = [e.kind for e in session.query(Event).filter_by(entity="machine")]
    assert kinds == ["machine.added", "machine.down", "machine.running", "machine.removed"]
    assert machines(session) == []
    _add(session, "Piqueuse", None)  # le nom redevient libre


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url="sqlite://", clock=lambda: NOW, replan_check_seconds=None)
    create_all(app.state.engine)
    with TestClient(app) as c:
        login_owner(c)
        yield c


def _post(client: TestClient, path: str, body: str = "") -> int:
    return client.post(path, content=body, headers=FORM).status_code


def test_screen_adds_breaks_and_repairs_a_machine(client: TestClient) -> None:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        ids = _workshop(s)
        s.commit()
    assert text("machine.empty") in client.get("/machines").text
    assert text("more.no_machine") in client.get("/plus").text
    assert _post(client, "/machines", f"name=Surfileuse&operation={ids['FIN']}") == 200
    page = client.get("/machines").text
    assert "Surfileuse" in page and text("machine.running") in page
    assert text("machine.stopped", work="Finition") not in page

    assert _post(client, "/machines/1/panne") == 200
    page = client.get("/machines").text
    assert text("machine.stopped", work="Finition") in page
    assert text("more.broken", count=1) in client.get("/plus").text
    assert text("issue.machine_down", name="Surfileuse") in client.get("/blocages").text

    assert _post(client, "/machines/1/marche") == 200
    assert text("machine.stopped", work="Finition") not in client.get("/machines").text
    assert _post(client, "/machines/1/retirer") == 200
    assert "Surfileuse" not in client.get("/machines").text
    assert _post(client, "/machines/1/panne") == 404


@pytest.mark.parametrize("operation", ["", "abc", "999", "-1"])
def test_refused_form_keeps_what_was_typed(client: TestClient, operation: str) -> None:
    body = f"name=Ma+brodeuse&operation={operation}"
    page = client.post("/machines", content=body, headers=FORM)
    assert page.status_code == 422
    assert text("machine.error.operation") in page.text and 'value="Ma brodeuse"' in page.text


def test_breakdown_asks_to_review_the_plan(client: TestClient) -> None:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        ids = _workshop(s)
        order = [ids["ASM1"], ids["ASM2"], ids["FIN1"], ids["FIN2"]]
        plan = manual_plan(s, _plan(order), at=NOW, actor="owner", min_batches=5)
        validate_plan(s, plan, at=NOW, actor="owner", min_batches=5)
        _add(s, "F1", ids["FIN"])
        s.commit()
    assert text("plan.review") not in client.get("/machines").text
    _post(client, "/machines/1/panne")
    assert text("plan.review") in client.get("/machines").text
    assert _post(client, "/plan/changer") == 200
    assert "Finition" in client.get("/plan").text
