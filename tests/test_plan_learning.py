"""Rapport hebdomadaire des écarts entre plan proposé et plan validé (ADR 0035)."""

from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from atelier.models import utcnow
from atelier.planning.learning import (
    ChangeKind,
    Outcome,
    ReasonNamesWorkerError,
    classify_change,
    weekly_report,
)
from atelier.planning.schemas import PlannedCard, PlanProposal, UnassignedCard
from atelier.planning.service import (
    change_assignment,
    propose_plan,
    reject_plan,
    validate_plan,
)
from tests.fake_anthropic import FakeClient, connection_error, submit
from tests.test_plan_service import KW, NOW, _good, cards  # noqa: F401  (fixture)
from tools.apprentissage.report import render

MOVE = {"at": NOW, "min_batches": 5, "actor": "owner"}


def _this_week() -> date:
    today = utcnow().date()
    return today - timedelta(days=today.weekday())


def _proposal(*rows: tuple[int, str, int], unassigned: tuple[int, ...] = ()) -> PlanProposal:
    return PlanProposal(
        assignments=[PlannedCard(card_id=c, worker_code=w, position=p) for c, w, p in rows],
        unassigned=[UnassignedCard(card_id=c, reason="personne") for c in unassigned],
    )


def test_change_kinds() -> None:
    before = _proposal((1, "A1", 0), (2, "A1", 1), unassigned=(3,))
    assert classify_change(before, _proposal((1, "A1", 0), (2, "B2", 0)), 2) is (
        ChangeKind.OTHER_WORKER
    )
    assert classify_change(before, _proposal((2, "A1", 0), (1, "A1", 1)), 2) is (
        ChangeKind.NEW_RANK
    )
    assert classify_change(before, _proposal((1, "A1", 0), (2, "A1", 1), (3, "B2", 0)), 3) is (
        ChangeKind.PLACED
    )
    assert classify_change(before, before, 1) is None


def test_changed_then_validated_plan_is_reported_with_its_reason(
    session: Session,
    cards: dict[str, int],  # noqa: F811
) -> None:
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    change_assignment(
        session, plan, cards["FIN"], "A1", 1, reason="  même main pour la suite  ", **MOVE
    )
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")

    report = weekly_report(session, _this_week())
    assert report.outcomes == {Outcome.VALIDATED_CHANGED: 1}
    assert [(c.kind, c.card_kind, c.operation, c.reason) for c in report.changes] == [
        (ChangeKind.OTHER_WORKER, "batch", "FIN", "même main pour la suite")
    ]


def test_every_outcome_is_counted(session: Session, cards: dict[str, int]) -> None:  # noqa: F811
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    reject_plan(session, plan, actor="owner")
    bad = submit([(cards["ASM"], "C3", 0), (cards["FIN"], "B2", 0)])
    propose_plan(session, FakeClient(bad), at=NOW, **KW)
    propose_plan(session, FakeClient(connection_error()), at=NOW, **KW)
    propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW)  # encore en attente

    report = weekly_report(session, _this_week())
    assert report.outcomes == {
        Outcome.VALIDATED_AS_IS: 1,
        Outcome.REJECTED: 1,
        Outcome.REFUSED_BY_CHECK: 1,
        Outcome.OUTAGE: 1,
        Outcome.NO_DECISION: 1,
    }
    assert report.violations == {"absent": 1}
    assert report.changes == []


def test_other_weeks_are_left_out(session: Session, cards: dict[str, int]) -> None:  # noqa: F811
    propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW)
    assert weekly_report(session, _this_week() - timedelta(days=7)).outcomes == {}
    assert weekly_report(session, _this_week() + timedelta(days=7)).outcomes == {}


@pytest.mark.parametrize("reason", ["Prénomdeux est fatiguée", "plutôt b2 sur la finition"])
def test_reason_naming_a_worker_is_refused_and_nothing_is_saved(
    session: Session,
    cards: dict[str, int],  # noqa: F811
    reason: str,
) -> None:
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    with pytest.raises(ReasonNamesWorkerError):
        change_assignment(session, plan, cards["FIN"], "A1", 1, reason=reason, **MOVE)
    assert {a.card_id: a.worker.code for a in plan.assignments}[cards["FIN"]] == "B2"
    assert weekly_report(session, _this_week()).changes == []


def test_reason_is_short(session: Session, cards: dict[str, int]) -> None:  # noqa: F811
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    with pytest.raises(ValueError):
        change_assignment(session, plan, cards["FIN"], "A1", 1, reason="x" * 201, **MOVE)


def test_report_names_no_worker(session: Session, cards: dict[str, int]) -> None:  # noqa: F811
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    change_assignment(session, plan, cards["FIN"], "A1", 1, reason="suite du lot", **MOVE)
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")

    text = render(weekly_report(session, _this_week()))
    assert "suite du lot" in text and "FIN" in text
    for code in ("A1", "B2", "C3", "Prénom"):
        assert code not in text
