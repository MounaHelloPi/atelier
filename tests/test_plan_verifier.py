from datetime import date, datetime

import pytest

from atelier.planning.schemas import (
    CardView,
    PlannedCard,
    PlanProposal,
    Snapshot,
    UnassignedCard,
    WorkerView,
)
from atelier.planning.verifier import verify

AT = datetime(2027, 1, 4, 8, 0)


def _card(card_id: int, step: int, status: str = "todo", batch: int = 1) -> CardView:
    return CardView(
        id=card_id,
        kind="batch",
        order_id=1,
        urgent=False,
        due_date=date(2027, 1, 10),
        variant="H-S",
        operation=["ASM", "FIN"][step],
        step=step,
        batch_number=batch,
        quantity=10,
        status=status,  # type: ignore[arg-type]
        estimated_minutes=10,
    )


CUT = CardView(
    id=9,
    kind="cutting",
    order_id=2,
    urgent=True,
    due_date=date(2027, 1, 8),
    variant="P-M",
    quantity=20,
    status="todo",
)


def _snapshot(**overrides: object) -> Snapshot:
    workers = [
        WorkerView(code="A1", present=True, operations=["ASM", "FIN"], can_cut=False),
        WorkerView(code="B2", present=True, operations=["FIN"], can_cut=True),
        WorkerView(code="C3", present=False, operations=["ASM", "FIN"], can_cut=True),
    ]
    data: dict[str, object] = {
        "at": AT,
        "workers": workers,
        "cards": [_card(1, 0), _card(2, 1), CUT],
    }
    data.update(overrides)
    return Snapshot(**data)  # type: ignore[arg-type]


def _plan(*rows: tuple[int, str, int], unassigned: tuple[int, ...] = ()) -> PlanProposal:
    return PlanProposal(
        assignments=[PlannedCard(card_id=c, worker_code=w, position=p) for c, w, p in rows],
        unassigned=[UnassignedCard(card_id=c, reason="x") for c in unassigned],
    )


VALID = ((1, "A1", 0), (2, "B2", 0), (9, "B2", 1))


def _codes(snapshot: Snapshot, proposal: PlanProposal) -> set[tuple[str, int | None]]:
    return {(v.code, v.card_id) for v in verify(snapshot, proposal)}


def test_valid_plan_has_no_violation() -> None:
    assert verify(_snapshot(), _plan(*VALID)) == []


def test_absent_worker_is_refused() -> None:
    plan = _plan((1, "A1", 0), (2, "B2", 0), (9, "C3", 0))
    assert ("absent", 9) in _codes(_snapshot(), plan)


def test_missing_skill_is_refused() -> None:
    plan = _plan((1, "B2", 0), (2, "B2", 1), (9, "B2", 2))
    assert ("skill", 1) in _codes(_snapshot(), plan)


def test_cutting_needs_the_cutting_skill() -> None:
    plan = _plan((1, "A1", 0), (2, "B2", 0), (9, "A1", 1))
    assert ("skill", 9) in _codes(_snapshot(), plan)


def test_operation_order_same_worker_is_refused() -> None:
    plan = _plan((1, "A1", 1), (2, "A1", 0), (9, "B2", 0))
    assert ("operation_order", 2) in _codes(_snapshot(), plan)


def test_next_step_without_previous_step_is_refused() -> None:
    plan = _plan((2, "B2", 0), (9, "B2", 1), unassigned=(1,))
    codes = _codes(_snapshot(), plan)
    assert ("operation_order", 2) in codes
    assert ("forgotten", 1) in codes


def test_forgotten_batch_is_refused() -> None:
    plan = _plan((1, "A1", 0), (9, "B2", 0))
    assert ("forgotten", 2) in _codes(_snapshot(), plan)


def test_duplicate_batch_is_refused() -> None:
    plan = _plan(*VALID, (1, "A1", 5))
    assert ("duplicate", 1) in _codes(_snapshot(), plan)


def test_assigned_and_unassigned_at_once_is_a_duplicate() -> None:
    plan = _plan(*VALID, unassigned=(2,))
    assert ("duplicate", 2) in _codes(_snapshot(), plan)


def test_in_progress_batch_moved_to_another_worker_is_refused() -> None:
    snapshot = _snapshot(
        workers=[
            WorkerView(
                code="A1", present=True, operations=["ASM", "FIN"], can_cut=False, current_card_id=1
            ),
            WorkerView(code="B2", present=True, operations=["ASM", "FIN"], can_cut=True),
        ],
        cards=[_card(1, 0, status="in_progress"), _card(2, 1), CUT],
    )
    plan = _plan((1, "B2", 0), (2, "B2", 1), (9, "B2", 2))
    assert ("in_progress_moved", 1) in _codes(snapshot, plan)


def test_in_progress_batch_must_stay_first() -> None:
    snapshot = _snapshot(
        workers=[
            WorkerView(
                code="A1", present=True, operations=["ASM", "FIN"], can_cut=True, current_card_id=1
            ),
            WorkerView(code="B2", present=True, operations=["FIN"], can_cut=False),
        ],
        cards=[_card(1, 0, status="in_progress"), _card(2, 1), CUT],
    )
    plan = _plan((9, "A1", 0), (1, "A1", 1), (2, "B2", 0))
    assert ("in_progress_moved", 1) in _codes(snapshot, plan)
    ok = _plan((1, "A1", 0), (9, "A1", 1), (2, "B2", 0))
    assert verify(snapshot, ok) == []


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((*VALID, (77, "A1", 9)), ("unknown_card", 77)),
        (((1, "A1", 0), (2, "ZZ", 0), (9, "B2", 1)), ("unknown_worker", 2)),
    ],
)
def test_unknown_card_or_worker_is_refused(
    rows: tuple[tuple[int, str, int], ...], expected: tuple[str, int]
) -> None:
    assert expected in _codes(_snapshot(), _plan(*rows))


def test_same_position_twice_in_a_queue_is_refused() -> None:
    plan = _plan((1, "A1", 0), (2, "B2", 0), (9, "B2", 0))
    assert any(v.code == "position" for v in verify(_snapshot(), plan))


def test_card_can_stay_unassigned_only_when_nobody_present_can_do_it() -> None:
    snapshot = _snapshot(
        workers=[WorkerView(code="A1", present=True, operations=["ASM", "FIN"], can_cut=False)]
    )
    plan = _plan((1, "A1", 0), (2, "A1", 1), unassigned=(9,))
    assert verify(snapshot, plan) == []
    unjustified = _plan((1, "A1", 0), unassigned=(2, 9))
    assert ("forgotten", 2) in _codes(snapshot, unjustified)


def test_in_progress_batch_of_an_absent_worker_can_be_reassigned() -> None:
    snapshot = _snapshot(
        workers=[
            WorkerView(
                code="A1", present=False, operations=["ASM", "FIN"], can_cut=True, current_card_id=1
            ),
            WorkerView(code="B2", present=True, operations=["ASM", "FIN"], can_cut=True),
        ],
        cards=[_card(1, 0, status="in_progress"), _card(2, 1), CUT],
    )
    plan = _plan((1, "B2", 0), (2, "B2", 1), (9, "B2", 2))
    assert verify(snapshot, plan) == []


def _paused_snapshot(holder_present: bool) -> Snapshot:
    paused = _card(1, 0).model_copy(update={"status": "paused", "held_by": "A1"})
    return _snapshot(
        workers=[
            WorkerView(code="A1", present=holder_present, operations=["ASM", "FIN"], can_cut=True),
            WorkerView(code="B2", present=True, operations=["ASM", "FIN"], can_cut=True),
        ],
        cards=[paused, _card(2, 1), CUT],
    )


def test_paused_batch_stays_with_its_worker_and_comes_first() -> None:
    snapshot = _paused_snapshot(holder_present=True)
    ok = _plan((1, "A1", 0), (2, "A1", 1), (9, "B2", 0))
    assert verify(snapshot, ok) == []
    after_todo = _plan((9, "A1", 0), (1, "A1", 1), (2, "A1", 2))
    assert ("paused_moved", 1) in _codes(snapshot, after_todo)
    moved = _plan((1, "B2", 0), (2, "B2", 1), (9, "A1", 0))
    assert ("paused_moved", 1) in _codes(snapshot, moved)
    forgotten = _plan((9, "B2", 0), unassigned=(1, 2))
    assert ("paused_moved", 1) in _codes(snapshot, forgotten)


def test_paused_batch_of_an_absent_worker_waits_or_goes_to_another() -> None:
    snapshot = _paused_snapshot(holder_present=False)
    waits = _plan((9, "B2", 0), unassigned=(1, 2))
    assert verify(snapshot, waits) == []
    # Tâche 2.1 : sa titulaire absente, le lot peut être repris par une ouvrière présente.
    moved = _plan((1, "B2", 0), (2, "B2", 1), (9, "B2", 2))
    assert verify(snapshot, moved) == []
    # Les autres vérifications s'appliquent toujours à la reprise.
    to_absent = _plan((1, "A1", 0), (2, "B2", 0), (9, "B2", 1))
    assert ("absent", 1) in _codes(snapshot, to_absent)
