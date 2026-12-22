"""Recette, point 5 : une carte « sans ouvrière » dit sa vraie raison."""

from datetime import date, datetime

from atelier.i18n import translate
from atelier.planning.planner import build_plan
from atelier.planning.rules import parse_rules
from atelier.planning.schemas import CardView, Snapshot, WorkerView
from atelier.planning.service import DEFAULT_RULES

AT = datetime(2027, 1, 4, 8, 0)


def _card(card_id: int, operation: str, step: int, **extra: object) -> CardView:
    return CardView(
        id=card_id,
        kind="batch",
        order_id=1,
        urgent=False,
        due_date=date(2027, 1, 20),
        variant="ROBE-M",
        operation=operation,
        step=step,
        batch_number=1,
        quantity=10,
        status="todo",
        estimated_minutes=30,
        **extra,  # type: ignore[arg-type]
    )


def _reasons(cards: list[CardView]) -> dict[int, str]:
    worker = WorkerView(code="C01", present=True, operations=["ASM"], can_cut=False)
    proposal = build_plan(
        Snapshot(at=AT, workers=[worker], cards=cards), parse_rules(DEFAULT_RULES)
    )
    return {u.card_id: u.reason for u in proposal.unassigned}


def test_blocked_card_says_its_cause() -> None:
    reasons = _reasons([_card(1, "ASM", 1, blocked="material")])
    cause = translate("fr", "blockage.cause.material")
    assert reasons[1] == translate("fr", "plan.reason.blocked", cause=cause)


def test_nobody_present_knows_the_operation() -> None:
    assert _reasons([_card(1, "BRODE", 1)])[1] == translate("fr", "plan.reason.nobody")


def test_next_step_waits_for_the_one_before() -> None:
    reasons = _reasons([_card(1, "BRODE", 1), _card(2, "ASM", 2)])
    assert reasons[2] == translate("fr", "plan.reason.waiting")
