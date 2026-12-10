from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from atelier.models import (
    Article,
    Assignment,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    Plan,
    PlanStatus,
    ProductionOrder,
    Punch,
    PunchKind,
    Variant,
    Worker,
)
from atelier.punching import (
    PunchRefusedError,
    UnknownWorkerError,
    card_duration_seconds,
    create_worker,
    operation_time,
    punch,
)

T0 = datetime(2027, 1, 4, 8, 0)


@pytest.fixture
def op(session: Session) -> Operation:
    o = Operation(code="ASM", name="Assemblage")
    session.add(o)
    session.flush()
    return o


@pytest.fixture
def launched(session: Session, op: Operation) -> ProductionOrder:
    article = Article(name="Hoodie")
    order = ProductionOrder(article=article, due_date=date(2027, 1, 10))
    order.lines.append(OrderLine(variant=Variant(article=article, sku="H-S"), quantity=50))
    order.steps.append(OrderStep(position=0, operation_id=op.id, estimated_seconds_per_piece=60))
    order.status = OrderStatus.LAUNCHED
    session.add(order)
    session.flush()
    return order


def _card(session: Session, order: ProductionOrder, op: Operation, qty: int = 10) -> Card:
    c = Card(order=order, kind=CardKind.BATCH, operation_id=op.id, quantity=qty)
    session.add(c)
    session.flush()
    return c


def test_unknown_code_is_refused_and_nothing_recorded(session: Session) -> None:
    with pytest.raises(UnknownWorkerError):
        punch(session, "NOPE", PunchKind.ARRIVAL, at=T0)
    assert session.query(Punch).count() == 0


def test_inactive_worker_is_refused(session: Session) -> None:
    w = create_worker(session, "A12", "Prénom", actor="owner")
    w.active = False
    with pytest.raises(UnknownWorkerError):
        punch(session, "A12", PunchKind.ARRIVAL, at=T0)


def test_code_is_case_insensitive_and_trimmed(session: Session) -> None:
    create_worker(session, "a12", "Prénom", actor="owner")
    assert punch(session, " A12 ", PunchKind.ARRIVAL, at=T0).kind is PunchKind.ARRIVAL


def test_worker_code_must_be_unique_and_opaque(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    with pytest.raises(ValueError):
        create_worker(session, "a12", "Autre", actor="owner")
    with pytest.raises(ValueError):
        create_worker(session, "a b", "Autre", actor="owner")
    with pytest.raises(ValueError):
        create_worker(session, "B1", " ", actor="owner")


def test_arrival_and_departure_sequence(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.DEPARTURE, at=T0)
    assert err.value.key == "punch.error.not_present"
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.ARRIVAL, at=T0 + timedelta(minutes=1))
    assert err.value.key == "punch.error.already_present"
    punch(session, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=8))


def test_arrival_of_a_new_day_is_accepted_without_departure(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.ARRIVAL, at=T0 + timedelta(days=1))


def test_card_start_and_end(session: Session, launched: ProductionOrder, op: Operation) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    assert card.status is CardStatus.IN_PROGRESS
    punch(session, "A12", PunchKind.CARD_END, at=T0 + timedelta(minutes=12), card_id=card.id)
    assert card.status is CardStatus.DONE
    assert card_duration_seconds(session, card) == 12 * 60


def test_card_start_refusals(session: Session, launched: ProductionOrder, op: Operation) -> None:
    card = _card(session, launched, op)
    other = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    create_worker(session, "B34", "Prénom", actor="owner")

    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    assert err.value.key == "punch.error.not_present"

    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "B34", PunchKind.ARRIVAL, at=T0)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=9999)
    assert err.value.key == "punch.error.unknown_card"

    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=other.id)
    assert err.value.key == "punch.error.card_in_progress"
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "B34", PunchKind.CARD_START, at=T0, card_id=card.id)
    assert err.value.key == "punch.error.card_not_available"


def test_card_of_a_draft_order_cannot_start(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    launched.status = OrderStatus.DRAFT
    session.flush()
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    assert err.value.key == "punch.error.card_not_available"


def test_card_end_refusals(session: Session, launched: ProductionOrder, op: Operation) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    create_worker(session, "B34", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "B34", PunchKind.ARRIVAL, at=T0)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.CARD_END, at=T0, card_id=card.id)
    assert err.value.key == "punch.error.card_not_yours"
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "B34", PunchKind.CARD_END, at=T0, card_id=card.id)
    assert err.value.key == "punch.error.card_not_yours"


def test_departure_pauses_the_card_and_the_night_is_not_counted(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0 + timedelta(hours=7), card_id=card.id)
    departure = punch(session, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=8))
    assert departure.card_id == card.id
    assert card.status is CardStatus.PAUSED
    assert card_duration_seconds(session, card) == 3600

    next_day = T0 + timedelta(days=1)
    punch(session, "A12", PunchKind.ARRIVAL, at=next_day)
    punch(session, "A12", PunchKind.CARD_START, at=next_day, card_id=card.id)
    assert card.status is CardStatus.IN_PROGRESS
    punch(session, "A12", PunchKind.CARD_END, at=next_day + timedelta(minutes=30), card_id=card.id)
    assert card.status is CardStatus.DONE
    assert card_duration_seconds(session, card) == 3600 + 1800


def test_departure_without_card_records_no_card(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    assert punch(session, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=8)).card_id is None


def _plan_for(session: Session, card: Card, code: str, status: PlanStatus) -> Plan:
    worker = session.query(Worker).filter_by(code=code).one()
    plan = Plan(
        status=status,
        assignments=[Assignment(card_id=card.id, worker_id=worker.id, position=0)],
    )
    session.add(plan)
    session.flush()
    return plan


def _paused_by_a12(session: Session, order: ProductionOrder, op: Operation) -> Card:
    """A12 commence la carte, travaille une heure et part : la carte est en pause chez elle."""
    card = _card(session, order, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    create_worker(session, "B34", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    punch(session, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
    return card


def test_paused_card_is_not_resumed_by_another_without_a_validated_plan(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _paused_by_a12(session, launched, op)
    next_day = T0 + timedelta(days=1)
    punch(session, "B34", PunchKind.ARRIVAL, at=next_day)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "B34", PunchKind.CARD_START, at=next_day, card_id=card.id)
    assert err.value.key == "punch.error.card_paused_other"
    # Un plan seulement proposé ne suffit pas : la propriétaire ne l'a pas validé.
    _plan_for(session, card, "B34", PlanStatus.PROPOSED)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "B34", PunchKind.CARD_START, at=next_day, card_id=card.id)
    assert err.value.key == "punch.error.card_paused_other"
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "B34", PunchKind.CARD_END, at=next_day, card_id=card.id)
    assert err.value.key == "punch.error.card_not_yours"


def test_paused_card_of_an_absent_worker_is_resumed_when_the_validated_plan_assigns_it(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _paused_by_a12(session, launched, op)
    _plan_for(session, card, "B34", PlanStatus.VALIDATED)
    next_day = T0 + timedelta(days=1)
    punch(session, "B34", PunchKind.ARRIVAL, at=next_day)
    punch(session, "B34", PunchKind.CARD_START, at=next_day, card_id=card.id)
    assert card.status is CardStatus.IN_PROGRESS
    # A12 arrive ensuite : le lot n'est plus le sien.
    punch(session, "A12", PunchKind.ARRIVAL, at=next_day + timedelta(minutes=5))
    with pytest.raises(PunchRefusedError) as err:
        punch(
            session, "A12", PunchKind.CARD_END, at=next_day + timedelta(minutes=6), card_id=card.id
        )
    assert err.value.key == "punch.error.card_not_yours"
    punch(session, "B34", PunchKind.CARD_END, at=next_day + timedelta(minutes=30), card_id=card.id)
    assert card.status is CardStatus.DONE
    # Durée du lot = intervalles des deux ouvrières : 1 h pour A12, 30 min pour B34.
    assert card_duration_seconds(session, card) == 3600 + 1800


def test_paused_card_is_not_taken_from_a_present_worker(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _paused_by_a12(session, launched, op)
    _plan_for(session, card, "B34", PlanStatus.VALIDATED)
    next_day = T0 + timedelta(days=1)
    punch(session, "A12", PunchKind.ARRIVAL, at=next_day)
    punch(session, "B34", PunchKind.ARRIVAL, at=next_day)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "B34", PunchKind.CARD_START, at=next_day, card_id=card.id)
    assert err.value.key == "punch.error.card_paused_other"
    # Sa titulaire, elle, le reprend toujours.
    punch(session, "A12", PunchKind.CARD_START, at=next_day, card_id=card.id)
    assert card.status is CardStatus.IN_PROGRESS


def test_punch_in_the_past_of_the_last_one_is_refused(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    with pytest.raises(PunchRefusedError) as err:
        punch(session, "A12", PunchKind.DEPARTURE, at=T0 - timedelta(minutes=1))
    assert err.value.key == "punch.error.time"


def test_exit_pauses_the_card_and_return_resumes_it_without_the_exit_time(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    exit_ = punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=20))
    assert exit_.card_id == card.id
    assert card.status is CardStatus.PAUSED
    back = punch(session, "A12", PunchKind.RETURN, at=T0 + timedelta(minutes=65))
    assert back.card_id == card.id
    assert card.status is CardStatus.IN_PROGRESS
    punch(session, "A12", PunchKind.CARD_END, at=T0 + timedelta(minutes=75), card_id=card.id)
    # 20 min avant la sortie + 10 min après le retour ; les 45 min de sortie sont déduites.
    assert card_duration_seconds(session, card) == 30 * 60


def test_exit_without_card_and_return(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    assert punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=5)).card_id is None
    assert punch(session, "A12", PunchKind.RETURN, at=T0 + timedelta(minutes=9)).card_id is None


def test_exit_and_return_refusals(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")

    def refused(kind: PunchKind, minutes: int, card_id: int | None = None) -> str:
        with pytest.raises(PunchRefusedError) as err:
            punch(session, "A12", kind, at=T0 + timedelta(minutes=minutes), card_id=card_id)
        return err.value.key

    assert refused(PunchKind.EXIT, 0) == "punch.error.not_present"
    assert refused(PunchKind.RETURN, 0) == "punch.error.not_out"
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    assert refused(PunchKind.RETURN, 1) == "punch.error.not_out"
    punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=2))
    assert refused(PunchKind.EXIT, 3) == "punch.error.already_out"
    assert refused(PunchKind.ARRIVAL, 3) == "punch.error.already_present"
    assert refused(PunchKind.CARD_START, 3, card.id) == "punch.error.out"


def test_departure_during_an_exit_is_accepted(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=10))
    departure = punch(session, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=2))
    assert departure.card_id is None  # le lot est déjà en pause depuis la sortie
    assert card.status is CardStatus.PAUSED
    assert card_duration_seconds(session, card) == 10 * 60


def test_return_does_not_resume_a_card_given_to_another(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    create_worker(session, "B34", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "B34", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=10))
    # Sortie = absente pour le plan : le plan validé donne le lot à B34, qui le reprend.
    _plan_for(session, card, "B34", PlanStatus.VALIDATED)
    punch(session, "B34", PunchKind.CARD_START, at=T0 + timedelta(minutes=40), card_id=card.id)
    back = punch(session, "A12", PunchKind.RETURN, at=T0 + timedelta(minutes=50))
    assert back.card_id is None
    assert card.status is CardStatus.IN_PROGRESS  # toujours chez B34


def test_return_does_not_resume_a_card_the_validated_plan_gives_to_another(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    card = _card(session, launched, op)
    create_worker(session, "A12", "Prénom", actor="owner")
    create_worker(session, "B34", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=10))
    _plan_for(session, card, "B34", PlanStatus.VALIDATED)
    back = punch(session, "A12", PunchKind.RETURN, at=T0 + timedelta(minutes=50))
    assert back.card_id is None
    assert card.status is CardStatus.PAUSED
    # Elle reste la titulaire, présente : B34 ne peut plus le prendre, elle peut le reprendre.
    punch(session, "A12", PunchKind.CARD_START, at=T0 + timedelta(minutes=51), card_id=card.id)
    assert card.status is CardStatus.IN_PROGRESS


def test_exit_records_no_reason(session: Session) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.EXIT, at=T0 + timedelta(minutes=5))
    event = session.query(Event).filter_by(kind="punch.recorded").order_by(Event.id.desc()).first()
    assert event is not None and set(event.payload) == {"kind", "at", "card_id"}
    assert {c.name for c in Punch.__table__.columns} == {"id", "worker_id", "kind", "at", "card_id"}


def test_every_punch_is_traced_with_the_code_only(session: Session) -> None:
    from atelier.models import Event

    create_worker(session, "A12", "Prénomsecret", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    ev = session.query(Event).filter_by(kind="punch.recorded").one()
    assert ev.actor == "A12"
    assert "Prénomsecret" not in str(ev.payload)


def _done_card(
    session: Session,
    order: ProductionOrder,
    op: Operation,
    code: str,
    start: datetime,
    minutes: int,
    qty: int = 10,
) -> Card:
    card = _card(session, order, op, qty)
    punch(session, code, PunchKind.CARD_START, at=start, card_id=card.id)
    punch(session, code, PunchKind.CARD_END, at=start + timedelta(minutes=minutes), card_id=card.id)
    return card


def test_estimate_is_used_until_threshold_then_median(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    start = T0
    # 10 pièces par lot : 10, 20, 30, 40 minutes -> 60, 120, 180, 240 s par pièce
    for minutes in (10, 20, 30, 40):
        _done_card(session, launched, op, "A12", start, minutes)
        start += timedelta(hours=1)
    t = operation_time(session, op.id, estimated_seconds_per_piece=60, min_batches=5)
    assert (t.batches_measured, t.measured_seconds_per_piece, t.used_seconds_per_piece) == (
        4,
        None,
        60,
    )
    _done_card(session, launched, op, "A12", start, 100)  # 600 s par pièce
    t = operation_time(session, op.id, estimated_seconds_per_piece=60, min_batches=5)
    assert t.batches_measured == 5
    assert t.measured_seconds_per_piece == 180
    assert t.used_seconds_per_piece == 180
    assert t.estimated_seconds_per_piece == 60


def test_threshold_is_adjustable(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    _done_card(session, launched, op, "A12", T0, 10)
    t = operation_time(session, op.id, estimated_seconds_per_piece=60, min_batches=1)
    assert t.used_seconds_per_piece == 60
    t = operation_time(session, op.id, estimated_seconds_per_piece=999, min_batches=1)
    assert t.used_seconds_per_piece == 60


def test_empty_batches_and_cards_in_progress_are_ignored(
    session: Session, launched: ProductionOrder, op: Operation
) -> None:
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    _done_card(session, launched, op, "A12", T0, 10, qty=0)
    running = _card(session, launched, op)
    punch(session, "A12", PunchKind.CARD_START, at=T0 + timedelta(hours=1), card_id=running.id)
    t = operation_time(session, op.id, estimated_seconds_per_piece=60, min_batches=1)
    assert t.batches_measured == 0
    assert t.used_seconds_per_piece == 60


@pytest.mark.parametrize("raw", ["abc", "0", "-3"])
def test_invalid_median_threshold_is_refused_at_startup(
    raw: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atelier.config import SettingsError, load_settings

    monkeypatch.setenv("ATELIER_MEDIAN_MIN_BATCHES", raw)
    with pytest.raises(SettingsError):
        load_settings()


def test_median_threshold_comes_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    from atelier.config import load_settings

    monkeypatch.setenv("ATELIER_MEDIAN_MIN_BATCHES", "3")
    assert load_settings().median_min_batches == 3
    monkeypatch.delenv("ATELIER_MEDIAN_MIN_BATCHES")
    assert load_settings().median_min_batches == 5


def test_operation_time_refuses_a_zero_threshold(session: Session, op: Operation) -> None:
    with pytest.raises(ValueError):
        operation_time(session, op.id, estimated_seconds_per_piece=60, min_batches=0)


def test_default_clock_is_utc_without_timezone() -> None:
    from atelier.clock import utc_now

    now = utc_now()
    assert now.tzinfo is None
    assert abs((now - datetime.now(UTC).replace(tzinfo=None)).total_seconds()) < 5


def test_presence_day_follows_workshop_midnight(session: Session) -> None:
    # Heures UTC ; atelier en UTC+1 : 22:50 UTC = 23:50, 23:10 UTC = 00:10 le lendemain.
    create_worker(session, "A12", "Prénom", actor="owner")
    punch(session, "A12", PunchKind.ARRIVAL, at=datetime(2027, 1, 4, 22, 50))
    punch(session, "A12", PunchKind.ARRIVAL, at=datetime(2027, 1, 4, 23, 10))
    with pytest.raises(PunchRefusedError):
        punch(session, "A12", PunchKind.ARRIVAL, at=datetime(2027, 1, 5, 7, 0))


def test_workshop_time_conversion() -> None:
    from atelier.clock import set_workshop_timezone, to_local, workshop_day

    assert to_local(datetime(2027, 1, 4, 23, 10)) == datetime(2027, 1, 5, 0, 10)
    assert workshop_day(datetime(2027, 1, 4, 23, 10)).isoformat() == "2027-01-05"
    try:
        set_workshop_timezone("UTC")
        assert workshop_day(datetime(2027, 1, 4, 23, 10)).isoformat() == "2027-01-04"
    finally:
        set_workshop_timezone("Africa/Tunis")
