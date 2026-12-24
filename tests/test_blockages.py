"""Blocages (tâche 4.3, ADR 0026) : déclarés par la propriétaire, respectés par le plan."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, close_blockage, open_blockage, open_blockages
from atelier.board import build_board
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Blockage,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    PunchKind,
    Variant,
    Worker,
)
from atelier.planning.schemas import PlannedCard, PlanProposal, Snapshot, UnassignedCard
from atelier.planning.service import (
    PlanRefusedError,
    build_snapshot,
    change_assignment,
    manual_plan,
    set_skills,
    validate_plan,
)
from atelier.planning.verifier import verify
from atelier.punch_view import build_punch_view
from atelier.punching import create_worker, punch
from tests.database import database_url
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)
NOW = T0 + timedelta(hours=2)
FORM = {"content-type": "application/x-www-form-urlencoded"}


def _workshop(session: Session) -> dict[str, int]:
    """Deux lots sur ASM puis FIN ; A1, présente, sait tout faire."""
    asm, fin = Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")
    article = Article(name="Hoodie")
    variant = Variant(article=article, sku="H-S")
    order = ProductionOrder(
        article=article, due_date=date(2027, 1, 10), status=OrderStatus.IN_PRODUCTION
    )
    order.lines.append(OrderLine(variant=variant, quantity=20))
    for i, op in enumerate((asm, fin)):
        order.steps.append(OrderStep(position=i, operation=op, estimated_seconds_per_piece=60))
    session.add(order)
    ids = {}
    for batch in (1, 2):
        for op in (asm, fin):
            card = Card(
                order=order,
                kind=CardKind.BATCH,
                operation=op,
                variant=variant,
                batch_number=batch,
                quantity=10,
            )
            session.add(card)
            session.flush()
            ids[f"{op.code}{batch}"] = card.id
    worker = create_worker(session, "A1", "Prénomsecret", actor="owner")
    set_skills(session, worker, {asm.id, fin.id}, can_cut=False, actor="owner")
    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    return ids | {"ASM": asm.id, "FIN": fin.id}


@pytest.fixture
def ids(session: Session) -> dict[str, int]:
    return _workshop(session)


def _plan(assigned: list[int], unassigned: list[int] | None = None) -> PlanProposal:
    return PlanProposal(
        assignments=[
            PlannedCard(card_id=c, worker_code="A1", position=i) for i, c in enumerate(assigned)
        ],
        unassigned=[UnassignedCard(card_id=c, reason="machine") for c in unassigned or []],
    )


def _codes(snapshot: Snapshot, plan: PlanProposal) -> set[tuple[str, int | None]]:
    return {(v.code, v.card_id) for v in verify(snapshot, plan)}


def _snapshot(session: Session) -> Snapshot:
    return build_snapshot(session, NOW, min_batches=5)


def _block_operation(session: Session, operation_id: int) -> Blockage:
    return open_blockage(
        session, BlockageCause.MACHINE, at=NOW, actor="owner", operation_id=operation_id
    )


def test_without_blockage_a_card_cannot_be_held_back(session: Session, ids: dict[str, int]) -> None:
    plan = _plan([ids["ASM1"], ids["ASM2"]], [ids["FIN1"], ids["FIN2"]])
    assert _codes(_snapshot(session), plan) == {
        ("forgotten", ids["FIN1"]),
        ("forgotten", ids["FIN2"]),
    }


def test_blocked_operation_is_held_back_and_never_assigned(
    session: Session, ids: dict[str, int]
) -> None:
    _block_operation(session, ids["FIN"])
    snapshot = _snapshot(session)
    assert {c.id for c in snapshot.cards if c.blocked == "machine"} == {ids["FIN1"], ids["FIN2"]}
    held = _plan([ids["ASM1"], ids["ASM2"]], [ids["FIN1"], ids["FIN2"]])
    assert _codes(snapshot, held) == set()
    everything = _plan([ids["ASM1"], ids["ASM2"], ids["FIN1"], ids["FIN2"]])
    assert _codes(snapshot, everything) == {("blocked", ids["FIN1"]), ("blocked", ids["FIN2"])}


def test_blocked_card_must_still_be_mentioned(session: Session, ids: dict[str, int]) -> None:
    _block_operation(session, ids["FIN"])
    plan = _plan([ids["ASM1"], ids["ASM2"]], [ids["FIN1"]])
    assert _codes(_snapshot(session), plan) == {("forgotten", ids["FIN2"])}


def test_one_blocked_card_holds_only_its_batch(session: Session, ids: dict[str, int]) -> None:
    open_blockage(session, BlockageCause.MATERIAL, at=NOW, actor="owner", card_id=ids["ASM1"])
    held = _plan([ids["ASM2"], ids["FIN2"]], [ids["ASM1"], ids["FIN1"]])
    assert _codes(_snapshot(session), held) == set()


def test_paused_blocked_card_does_not_have_to_stay_in_her_queue(
    session: Session, ids: dict[str, int]
) -> None:
    open_blockage(session, BlockageCause.MACHINE, at=NOW, actor="owner", card_id=ids["ASM1"])
    snapshot = _snapshot(session)
    paused = snapshot.model_copy(
        update={
            "cards": [
                c.model_copy(update={"status": "paused", "held_by": "A1"})
                if c.id == ids["ASM1"]
                else c
                for c in snapshot.cards
            ]
        }
    )
    held = _plan([ids["ASM2"], ids["FIN2"]], [ids["ASM1"], ids["FIN1"]])
    assert _codes(paused, held) == set()


def test_card_in_progress_stays_with_its_worker(session: Session, ids: dict[str, int]) -> None:
    punch(session, "A1", PunchKind.CARD_START, at=T0, card_id=ids["ASM1"])
    _block_operation(session, ids["ASM"])
    plan = _plan([ids["ASM1"], ids["FIN1"]], [ids["ASM2"], ids["FIN2"]])
    assert _codes(_snapshot(session), plan) == set()


def test_old_trace_without_blockage_is_still_readable(
    session: Session, ids: dict[str, int]
) -> None:
    data = _snapshot(session).model_dump(mode="json")
    for card in data["cards"]:
        del card["blocked"]
    assert all(c.blocked is None for c in Snapshot.model_validate(data).cards)


def test_owner_cannot_assign_a_blocked_card(session: Session, ids: dict[str, int]) -> None:
    _block_operation(session, ids["FIN"])
    proposal = _plan([ids["ASM1"], ids["ASM2"]], [ids["FIN1"], ids["FIN2"]])
    plan = manual_plan(session, proposal, at=NOW, min_batches=5, actor="owner")
    with pytest.raises(PlanRefusedError):
        change_assignment(session, plan, ids["FIN1"], "A1", 5, at=NOW, min_batches=5, actor="owner")


def test_pending_plan_is_rechecked_once_the_blockage_is_lifted(
    session: Session, ids: dict[str, int]
) -> None:
    blockage = _block_operation(session, ids["FIN"])
    proposal = _plan([ids["ASM1"], ids["ASM2"]], [ids["FIN1"], ids["FIN2"]])
    plan = manual_plan(session, proposal, at=NOW, min_batches=5, actor="owner")
    close_blockage(session, blockage, at=NOW, actor="owner")
    with pytest.raises(PlanRefusedError):
        validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")


def test_board_skips_a_blocked_card(session: Session, ids: dict[str, int]) -> None:
    proposal = _plan([ids["ASM1"], ids["ASM2"], ids["FIN1"], ids["FIN2"]])
    plan = manual_plan(session, proposal, at=NOW, min_batches=5, actor="owner")
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")
    open_blockage(session, BlockageCause.MACHINE, at=NOW, actor="owner", card_id=ids["ASM1"])
    (row,) = build_board(session, NOW)
    assert row.next is not None and row.next.card_id == ids["ASM2"]
    # Le pointage propose le même lot que le grand écran.
    view = build_punch_view(session, session.query(Worker).one(), NOW)
    assert view.card is not None and view.card.id == ids["ASM2"]


def test_open_and_close_are_traced(session: Session, ids: dict[str, int]) -> None:
    blockage = _block_operation(session, ids["FIN"])
    assert open_blockages(session) == [blockage]
    close_blockage(session, blockage, at=NOW, actor="owner")
    close_blockage(session, blockage, at=NOW, actor="owner")  # double clic : sans effet
    assert open_blockages(session) == []
    kinds = [e.kind for e in session.query(Event).filter_by(entity="blockage")]
    assert kinds == ["blockage.opened", "blockage.closed"]


def test_refused_targets(session: Session, ids: dict[str, int]) -> None:
    _block_operation(session, ids["FIN"])
    with pytest.raises(BlockageError, match="already"):
        _block_operation(session, ids["FIN"])
    with pytest.raises(BlockageError, match="target"):
        _block_operation(session, 999)
    with pytest.raises(BlockageError, match="target"):
        open_blockage(session, BlockageCause.OTHER, at=NOW, actor="owner")
    card = session.get(Card, ids["ASM1"])
    assert card is not None
    card.status = CardStatus.DONE
    with pytest.raises(BlockageError, match="target"):
        open_blockage(session, BlockageCause.OTHER, at=NOW, actor="owner", card_id=card.id)


# Écrans ------------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), clock=lambda: NOW, replan_check_seconds=None)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        app.state.ids = _workshop(s)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _text(key: str) -> str:
    return str(escape(translate("fr", key)))


def _post(client: TestClient, url: str, body: str) -> int:
    return client.post(url, content=body, headers=FORM).status_code


def test_order_waits_then_starts_again_from_the_todo_list(client: TestClient) -> None:
    ids = client.app_state.ids  # type: ignore[attr-defined]
    page = client.get("/a-faire").text
    assert _text("hold.question") in page and "/ordres/1/reprise" not in page
    body = f"cause=material&lot={ids['ASM1']}&lot={ids['ASM2']}"
    response = client.post("/ordres/1/attente", content=body, headers=FORM)
    assert response.headers["location"] == "/a-faire?ouverte=1#commande-1"
    page = client.get("/a-faire?ouverte=1").text
    assert "<details open>" in page and "/ordres/1/reprise" in page
    assert _text("hold.tag").split("{")[0] in page
    assert _text("blockage.open") in client.get("/plan").text
    assert _post(client, "/ordres/1/attente", body) == 422  # déjà en attente
    assert _post(client, "/ordres/1/reprise", "cause=material") == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert open_blockages(s) == []
    assert _post(client, "/ordres/1/reprise", "cause=material") == 404


def test_only_some_lots_wait_and_one_cause_is_solved_at_a_time(client: TestClient) -> None:
    ids = client.app_state.ids  # type: ignore[attr-defined]
    assert _post(client, "/ordres/1/attente", f"cause=material&lot={ids['ASM1']}") == 303
    assert _post(client, "/ordres/1/attente", f"cause=instruction&lot={ids['ASM2']}") == 303
    assert _post(client, "/ordres/1/reprise", "cause=material") == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert [b.card_id for b in open_blockages(s)] == [ids["ASM2"]]


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ("cause=material", "hold.error.lot"),
        ("cause=material&lot=abc", "hold.error.lot"),
        ("cause=material&lot=999", "hold.error.lot"),
        ("cause=inconnue&lot=1", "blockage.error.cause"),
        ("cause=absence&lot=1", "blockage.error.cause"),
        ("cause=machine&lot=1", "blockage.error.cause"),  # se note à l'écran Machines
    ],
)
def test_refused_hold_changes_nothing(client: TestClient, body: str, error: str) -> None:
    response = client.post("/ordres/1/attente", content=body, headers=FORM)
    assert response.status_code == 422 and _text(error) in response.text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Blockage).count() == 0


def _hold_work(client: TestClient, operation: str) -> int:
    """Travail entier arrêté, comme le fait l'assistant."""
    operation_id = int(client.app_state.ids[operation])  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        open_blockage(s, BlockageCause.OTHER, at=NOW, actor="owner", operation_id=operation_id)
        s.commit()
    return operation_id


def test_work_stopped_by_the_assistant_starts_again_by_form(client: TestClient) -> None:
    url = f"/machines/travaux/{_hold_work(client, 'FIN')}/reprise"
    assert url in client.get("/machines").text  # même sans machine notée
    assert _post(client, url, "") == 303
    assert url not in client.get("/machines").text
    assert _post(client, url, "") == 404


def test_there_is_no_issue_screen_any_more(client: TestClient) -> None:
    for path in ("/blocages", "/journee/soucis", "/imprevus"):
        assert client.get(path).status_code == 404
        assert path not in client.get("/plus").text


def test_manual_plan_screen_holds_blocked_cards(client: TestClient) -> None:
    ids = client.app_state.ids  # type: ignore[attr-defined]
    _hold_work(client, "FIN")
    page = client.get("/plan/manuel").text
    assert page.count("<select") == 2  # les deux lots ASM ; les deux lots FIN sont bloqués
    assert page.count('name="worker_code"') == 4
    body = "&".join(
        f"card_id={ids[k]}&worker_code={'A1' if k.startswith('ASM') else ''}&position="
        for k in ("ASM1", "FIN1", "ASM2", "FIN2")
    )
    assert client.post("/plan/manuel", content=body, headers=FORM).status_code == 303
