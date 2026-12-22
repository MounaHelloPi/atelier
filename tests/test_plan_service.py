from datetime import date, datetime, timedelta

import anthropic
import pytest
from sqlalchemy.orm import Session

from atelier.cutting import cutting_cards, record_cut
from atelier.models import (
    Article,
    Card,
    CardKind,
    Event,
    Operation,
    Plan,
    PlanSource,
    PlanStatus,
    PunchKind,
    Worker,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning.schemas import PlannedCard, PlanProposal
from atelier.planning.service import (
    PlanRefusedError,
    active_rules,
    build_snapshot,
    change_assignment,
    current_plan,
    manual_plan,
    pending_plan,
    plan_changes,
    propose_plan,
    reject_plan,
    replay_decision,
    set_skills,
    validate_plan,
)
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from tests.fake_anthropic import (
    FakeClient,
    Response,
    Usage,
    connection_error,
    reading,
    submit,
    system_text,
)

T0 = datetime(2027, 1, 4, 8, 0)
NOW = T0 + timedelta(hours=2)
KW = {"model": "claude-sonnet-5-5", "max_steps": 4, "min_batches": 5, "actor": "owner"}


@pytest.fixture
def cards(session: Session) -> dict[str, int]:
    """Ordre lancé, coupé à 10 : un lot sur ASM puis FIN ; A1 et B2 présentes, C3 absente."""
    asm, fin = Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")
    article = Article(name="Hoodie")
    session.add_all([asm, fin, article])
    session.flush()
    save_tech_sheet(
        session,
        article,
        instructions="",
        steps=[
            StepInput(operation_id=asm.id, estimated_seconds_per_piece=60),
            StepInput(operation_id=fin.id, estimated_seconds_per_piece=30),
        ],
        actor="owner",
    )
    order = create_order(
        session, FakeShop({"H-S": "active"}), article, {"H-S": 10}, date(2027, 1, 10), actor="owner"
    )
    launch_order(session, order, actor="owner")
    for code, name in (("A1", "Prénomun"), ("B2", "Prénomdeux"), ("C3", "Prénomsecret")):
        create_worker(session, code, name, actor="owner")
    workers = {w.code: w for w in session.query(Worker)}
    set_skills(session, workers["A1"], {asm.id, fin.id}, can_cut=False, actor="owner")
    set_skills(session, workers["B2"], {fin.id}, can_cut=True, actor="owner")
    set_skills(session, workers["C3"], {asm.id, fin.id}, can_cut=True, actor="owner")
    punch(session, "B2", PunchKind.ARRIVAL, at=T0)
    cut = cutting_cards(session, order)[0]
    punch(session, "B2", PunchKind.CARD_START, at=T0, card_id=cut.id)
    punch(session, "B2", PunchKind.CARD_END, at=T0 + timedelta(minutes=30), card_id=cut.id)
    record_cut(session, cut, 10, default_batch_size=10, actor="owner")
    punch(session, "A1", PunchKind.ARRIVAL, at=T0 + timedelta(minutes=40))
    batches = session.query(Card).filter_by(kind=CardKind.BATCH).all()
    return {b.operation.code: b.id for b in batches if b.operation}


def test_worker_out_is_absent_for_the_plan(session: Session, cards: dict[str, int]) -> None:
    punch(session, "A1", PunchKind.EXIT, at=NOW - timedelta(minutes=5))
    by_code = {w.code: w for w in build_snapshot(session, NOW, min_batches=5).workers}
    assert not by_code["A1"].present and by_code["A1"].out
    assert not by_code["C3"].present and not by_code["C3"].out
    punch(session, "A1", PunchKind.RETURN, at=NOW)
    by_code = {w.code: w for w in build_snapshot(session, NOW, min_batches=5).workers}
    assert by_code["A1"].present and not by_code["A1"].out


def _good(cards: dict[str, int]) -> Response:
    return submit([(cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0)], summary="ok")


def test_snapshot_has_codes_skills_and_presence_but_no_name(
    session: Session, cards: dict[str, int]
) -> None:
    snap = build_snapshot(session, NOW, min_batches=5)
    by_code = {w.code: w for w in snap.workers}
    assert by_code["A1"].present and by_code["B2"].present and not by_code["C3"].present
    assert by_code["B2"].can_cut and by_code["B2"].operations == ["FIN"]
    assert {c.id: (c.operation, c.step, c.estimated_minutes) for c in snap.cards} == {
        cards["ASM"]: ("ASM", 0, 10),
        cards["FIN"]: ("FIN", 1, 5),
    }
    assert "Prénom" not in snap.model_dump_json()


def test_snapshot_says_who_did_the_previous_step(session: Session, cards: dict[str, int]) -> None:
    def previous() -> dict[int, str | None]:
        snapshot = build_snapshot(session, NOW, min_batches=5)
        return {c.id: c.previous_worker for c in snapshot.cards}

    assert previous() == {cards["ASM"]: None, cards["FIN"]: None}
    punch(session, "A1", PunchKind.CARD_START, at=T0 + timedelta(minutes=50), card_id=cards["ASM"])
    punch(session, "A1", PunchKind.CARD_END, at=NOW, card_id=cards["ASM"])
    assert previous() == {cards["FIN"]: "A1"}


def test_agent_plan_checked_and_proposed(session: Session, cards: dict[str, int]) -> None:
    client = FakeClient(reading(), _good(cards))
    decision = propose_plan(session, client, at=NOW, **KW)
    assert decision.violations == [] and decision.error is None
    plan = decision.plan
    assert plan is not None and plan.status is PlanStatus.PROPOSED
    assert plan.source is PlanSource.AGENT
    assert {(a.card_id, a.worker.code) for a in plan.assignments} == {
        (cards["ASM"], "A1"),
        (cards["FIN"], "B2"),
    }
    calls = client.messages.calls
    assert len(calls) == 2
    assert calls[0]["model"] == "claude-sonnet-5-5"
    assert calls[0]["tool_choice"] == {"type": "auto"}
    # Effort écrit dans le code, pas laissé à la valeur par défaut du modèle.
    assert all(call["output_config"] == {"effort": "medium"} for call in calls)
    assert "Commande urgente d'abord" in system_text(calls[0])
    # Cache de prompt : consigne identique à chaque étape, avec son repère.
    assert calls[1]["system"] == calls[0]["system"]
    assert calls[0]["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert all(call["cache_control"] == {"type": "ephemeral"} for call in calls)


def test_cached_tokens_are_traced(session: Session, cards: dict[str, int]) -> None:
    first = reading()
    first.usage = Usage(input_tokens=10, cache_creation_input_tokens=3000)
    last = _good(cards)
    last.usage = Usage(input_tokens=20, cache_read_input_tokens=3000)
    decision = propose_plan(session, FakeClient(first, last), at=NOW, **KW)
    event = session.get(Event, decision.event_id)
    assert event is not None
    payload = event.payload
    assert (payload["input_tokens"], payload["output_tokens"]) == (30, 100)
    assert (payload["cache_read_tokens"], payload["cache_write_tokens"]) == (3000, 3000)


def test_no_name_is_ever_sent_to_the_model(session: Session, cards: dict[str, int]) -> None:
    client = FakeClient(reading(), _good(cards))
    propose_plan(session, client, at=NOW, **KW)
    sent = client.messages.sent_text()
    assert "Prénom" not in sent
    assert "A1" in sent


def test_refused_plan_is_never_stored_but_traced(session: Session, cards: dict[str, int]) -> None:
    bad = submit([(cards["ASM"], "C3", 0), (cards["FIN"], "B2", 0)])
    decision = propose_plan(session, FakeClient(bad), at=NOW, **KW)
    assert decision.plan is None
    assert [v.code for v in decision.violations] == ["absent"]
    assert session.query(Plan).count() == 0
    event = session.get(Event, decision.event_id)
    assert event is not None and event.payload["accepted"] is False


def test_decision_is_traced_with_tokens_and_replayable(
    session: Session, cards: dict[str, int]
) -> None:
    bad = submit([(cards["ASM"], "B2", 0), (cards["FIN"], "B2", 1)])
    decision = propose_plan(session, FakeClient(reading(), bad), at=NOW, **KW)
    event = session.get(Event, decision.event_id)
    assert event is not None
    payload = event.payload
    assert (payload["input_tokens"], payload["output_tokens"], payload["steps"]) == (200, 100, 2)
    assert payload["rules_version"] == 1 and payload["model"] == "claude-sonnet-5-5"
    assert replay_decision(session, decision.event_id) == decision.violations
    assert [v.code for v in decision.violations] == ["skill"]


def test_step_limit_stops_the_agent(session: Session, cards: dict[str, int]) -> None:
    decision = propose_plan(session, FakeClient(*[reading()] * 4), at=NOW, **KW)
    assert decision.error == "max_steps" and decision.plan is None


def test_unreadable_plan_gets_an_error_then_a_second_try(
    session: Session, cards: dict[str, int]
) -> None:
    broken = Response(
        content=[
            {
                "type": "tool_use",
                "id": "x",
                "name": "submit_plan",
                "input": {"assignments": [{"card_id": "un"}]},
            }
        ]
    )
    client = FakeClient(broken, _good(cards))
    decision = propose_plan(session, client, at=NOW, **KW)
    assert decision.plan is not None
    last = client.messages.calls[1]["messages"][-1]["content"][0]
    assert last["is_error"] is True


def test_model_unavailable_and_refusal(session: Session, cards: dict[str, int]) -> None:
    down = propose_plan(session, FakeClient(connection_error()), at=NOW, **KW)
    assert down.error == "unavailable" and down.plan is None
    refusal = Response(content=[], stop_reason="refusal")
    refused = propose_plan(session, FakeClient(refusal), at=NOW, **KW)
    assert refused.error == "refusal" and refused.plan is None


@pytest.mark.parametrize(
    "error",
    [
        anthropic.AnthropicError("credentials refused"),  # dont CredentialsError (SDK 2.x)
        TypeError("Could not resolve authentication method"),
    ],
)
def test_authentication_failure_during_call_is_unavailable(
    session: Session, cards: dict[str, int], error: Exception
) -> None:
    """Identifiant présent mais refusé à l'appel : repli manuel, jamais une erreur 500."""
    down = propose_plan(session, FakeClient(error), at=NOW, **KW)
    assert down.error == "unavailable" and down.plan is None


def test_old_plan_followed_until_new_one_is_validated(
    session: Session, cards: dict[str, int]
) -> None:
    first = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert first is not None
    validate_plan(session, first, at=NOW, min_batches=5, actor="owner")
    assert current_plan(session) is first

    swap = submit([(cards["ASM"], "A1", 0), (cards["FIN"], "A1", 1)])
    second = propose_plan(session, FakeClient(swap), at=NOW, **KW).plan
    assert second is not None
    assert current_plan(session) is first
    assert pending_plan(session) is second
    changes = plan_changes(first, second)
    assert [(c.card_id, c.before, c.after) for c in changes] == [(cards["FIN"], "B2", "A1")]

    validate_plan(session, second, at=NOW, min_batches=5, actor="owner")
    assert current_plan(session) is second
    assert first.status is PlanStatus.SUPERSEDED


def test_owner_changes_an_assignment_and_code_rechecks(
    session: Session, cards: dict[str, int]
) -> None:
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    change_assignment(session, plan, cards["FIN"], "A1", 1, at=NOW, min_batches=5, actor="owner")
    assert {a.card_id: a.worker.code for a in plan.assignments}[cards["FIN"]] == "A1"
    with pytest.raises(PlanRefusedError) as err:
        change_assignment(
            session, plan, cards["ASM"], "B2", 0, at=NOW, min_batches=5, actor="owner"
        )
    assert "skill" in [v.code for v in err.value.violations]


def test_validation_rechecks_against_the_current_state(
    session: Session, cards: dict[str, int]
) -> None:
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    punch(session, "A1", PunchKind.DEPARTURE, at=NOW)
    with pytest.raises(PlanRefusedError):
        validate_plan(session, plan, at=NOW + timedelta(minutes=1), min_batches=5, actor="owner")
    assert plan.status is PlanStatus.PROPOSED


def test_manual_fallback_is_checked_too(session: Session, cards: dict[str, int]) -> None:
    good = PlanProposal(
        assignments=[
            PlannedCard(card_id=cards["ASM"], worker_code="A1", position=0),
            PlannedCard(card_id=cards["FIN"], worker_code="B2", position=0),
        ]
    )
    plan = manual_plan(session, good, at=NOW, min_batches=5, actor="owner")
    assert plan.source is PlanSource.MANUAL and plan.status is PlanStatus.PROPOSED
    bad = PlanProposal(
        assignments=[PlannedCard(card_id=cards["ASM"], worker_code="A1", position=0)]
    )
    with pytest.raises(PlanRefusedError):
        manual_plan(session, bad, at=NOW, min_batches=5, actor="owner")


def test_reject_keeps_the_current_plan(session: Session, cards: dict[str, int]) -> None:
    first = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert first is not None
    validate_plan(session, first, at=NOW, min_batches=5, actor="owner")
    second = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert second is not None
    reject_plan(session, second, actor="owner")
    assert current_plan(session) is first and pending_plan(session) is None


def test_rules_are_stored_and_versioned(session: Session) -> None:
    rules = active_rules(session)
    assert rules.version == 1 and "échéance la plus proche" in rules.text
    assert active_rules(session).id == rules.id


def test_justified_unassigned_cards_survive_validation(
    session: Session, cards: dict[str, int]
) -> None:
    punch(session, "A1", PunchKind.DEPARTURE, at=NOW - timedelta(minutes=5))
    unassigned = [
        {"card_id": cards["ASM"], "reason": "personne pour ASM"},
        {"card_id": cards["FIN"], "reason": "étape précédente non affectée"},
    ]
    decision = propose_plan(session, FakeClient(submit([], unassigned=unassigned)), at=NOW, **KW)
    plan = decision.plan
    assert plan is not None, decision.violations
    assert len(plan.unassigned) == 2
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")
    assert plan.status is PlanStatus.VALIDATED


def test_assigning_a_previously_unassigned_card(session: Session, cards: dict[str, int]) -> None:
    unassigned = [{"card_id": cards["FIN"], "reason": "x"}]
    only_asm = submit([(cards["ASM"], "A1", 0)], unassigned=unassigned)
    decision = propose_plan(session, FakeClient(only_asm), at=NOW, **KW)
    assert decision.plan is None  # FIN est faisable par B2 : non affectation injustifiée
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    change_assignment(session, plan, cards["FIN"], "A1", 1, at=NOW, min_batches=5, actor="owner")
    assert plan.unassigned == []


def test_validation_and_manual_plans_are_replayable(
    session: Session, cards: dict[str, int]
) -> None:
    good = PlanProposal(
        assignments=[
            PlannedCard(card_id=cards["ASM"], worker_code="A1", position=0),
            PlannedCard(card_id=cards["FIN"], worker_code="B2", position=0),
        ]
    )
    plan = manual_plan(session, good, at=NOW, min_batches=5, actor="owner")
    assert plan.decision_event_id is not None
    assert replay_decision(session, plan.decision_event_id) == []
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")
    validated = session.query(Event).filter_by(kind="plan.validated").one()
    assert replay_decision(session, validated.id) == []


def test_only_one_pending_and_one_validated_plan(session: Session, cards: dict[str, int]) -> None:
    from sqlalchemy.exc import IntegrityError

    first = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    second = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert first is not None and second is not None
    assert first.status is PlanStatus.SUPERSEDED and pending_plan(session) is second
    session.commit()
    session.add(Plan(status=PlanStatus.PROPOSED))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_agent_answers_every_tool_call_and_handles_truncation(
    session: Session, cards: dict[str, int]
) -> None:
    client = FakeClient(_good(cards))
    decision = propose_plan(session, client, at=NOW, **KW)
    event = session.get(Event, decision.event_id)
    assert event is not None
    last = event.payload["transcript"][-1]
    assert last["role"] == "user" and last["content"][0]["type"] == "tool_result"
    cut = Response(content=[], stop_reason="max_tokens")
    truncated = propose_plan(session, FakeClient(cut), at=NOW, **KW)
    assert truncated.error == "max_tokens" and truncated.plan is None


def test_snapshot_shows_a_paused_batch_and_its_worker(
    session: Session, cards: dict[str, int]
) -> None:
    punch(session, "A1", PunchKind.CARD_START, at=NOW - timedelta(minutes=30), card_id=cards["ASM"])
    punch(session, "A1", PunchKind.DEPARTURE, at=NOW - timedelta(minutes=10))
    snap = build_snapshot(session, NOW, min_batches=5)
    paused = next(c for c in snap.cards if c.id == cards["ASM"])
    assert (paused.status, paused.held_by) == ("paused", "A1")


def test_moving_a_card_first_shifts_the_others(session: Session) -> None:
    from tests.test_blockages import _workshop

    ids = _workshop(session)
    order = [ids["ASM1"], ids["FIN1"], ids["ASM2"], ids["FIN2"]]
    rows = [PlannedCard(card_id=c, worker_code="A1", position=i) for i, c in enumerate(order)]
    plan = manual_plan(
        session, PlanProposal(assignments=rows), at=NOW, min_batches=5, actor="owner"
    )
    change_assignment(session, plan, ids["ASM2"], "A1", 0, at=NOW, min_batches=5, actor="owner")
    queue = [a.card_id for a in sorted(plan.assignments, key=lambda a: a.position)]
    assert queue == [ids["ASM2"], ids["ASM1"], ids["FIN1"], ids["FIN2"]]
    assert sorted(a.position for a in plan.assignments) == [0, 1, 2, 3]
