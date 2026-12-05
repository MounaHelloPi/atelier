from collections import Counter
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from atelier.cutting import (
    CuttingRefusedError,
    cutting_cards,
    propose_batch_sizes,
    record_cut,
)
from atelier.models import (
    Article,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderStatus,
    ProductionOrder,
    PunchKind,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop

T0 = datetime(2027, 1, 4, 8, 0)


@pytest.fixture
def order(session: Session) -> ProductionOrder:
    ops = [Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")]
    article = Article(name="Hoodie")
    session.add_all([*ops, article])
    session.flush()
    save_tech_sheet(
        session,
        article,
        instructions="",
        steps=[
            StepInput(operation_id=ops[0].id, estimated_seconds_per_piece=60),
            StepInput(operation_id=ops[1].id, estimated_seconds_per_piece=30),
        ],
        actor="owner",
    )
    shop = FakeShop({"H-S": "active", "H-M": "active"})
    o = create_order(
        session, shop, article, {"H-S": 25, "H-M": 8}, date(2027, 1, 10), actor="owner"
    )
    launch_order(session, o, actor="owner")
    create_worker(session, "C01", "Prénom", actor="owner")
    punch(session, "C01", PunchKind.ARRIVAL, at=T0)
    return o


def _cut(session: Session, card: Card, minutes: int = 30) -> None:
    start = T0 + timedelta(hours=card.id)
    punch(session, "C01", PunchKind.CARD_START, at=start, card_id=card.id)
    punch(
        session, "C01", PunchKind.CARD_END, at=start + timedelta(minutes=minutes), card_id=card.id
    )


def _card(session: Session, order: ProductionOrder, sku: str) -> Card:
    return next(c for c in cutting_cards(session, order) if c.variant and c.variant.sku == sku)


def _batches(session: Session, order: ProductionOrder, sku: str) -> list[Card]:
    return [
        c
        for c in session.query(Card).filter_by(order_id=order.id, kind=CardKind.BATCH)
        if c.variant is not None and c.variant.sku == sku
    ]


@pytest.mark.parametrize(
    ("total", "size", "expected"),
    [(25, 10, [10, 10, 5]), (20, 10, [10, 10]), (3, 10, [3]), (0, 10, [])],
)
def test_proposed_batch_sizes(total: int, size: int, expected: list[int]) -> None:
    assert propose_batch_sizes(total, size) == expected


def test_proposal_refuses_bad_values() -> None:
    with pytest.raises(ValueError):
        propose_batch_sizes(10, 0)
    with pytest.raises(ValueError):
        propose_batch_sizes(-1, 10)


def test_launch_creates_one_cutting_card_per_variant(
    session: Session, order: ProductionOrder
) -> None:
    cards = cutting_cards(session, order)
    assert sorted((c.variant.sku, c.quantity) for c in cards if c.variant) == [
        ("H-M", 8),
        ("H-S", 25),
    ]
    assert all(c.status is CardStatus.TODO and c.operation_id is None for c in cards)


def test_starting_a_cut_moves_the_order_to_cutting(
    session: Session, order: ProductionOrder
) -> None:
    card = _card(session, order, "H-S")
    punch(session, "C01", PunchKind.CARD_START, at=T0, card_id=card.id)
    assert order.status is OrderStatus.CUTTING


def test_cut_quantity_only_after_the_cut_is_finished(
    session: Session, order: ProductionOrder
) -> None:
    card = _card(session, order, "H-S")
    with pytest.raises(CuttingRefusedError) as err:
        record_cut(session, card, 24, default_batch_size=10, actor="owner")
    assert err.value.key == "cut.error.not_finished"


def test_default_batches_total_equals_cut_quantity_on_every_step(
    session: Session, order: ProductionOrder
) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, default_batch_size=10, actor="owner")
    assert card.cut_quantity == 24
    batches = _batches(session, order, "H-S")
    per_step = Counter()
    for b in batches:
        per_step[b.operation_id] += b.quantity
    assert set(per_step.values()) == {24}
    assert len(per_step) == 2
    asm = sorted(
        (b.batch_number, b.quantity) for b in batches if b.operation and b.operation.code == "ASM"
    )
    assert asm == [(1, 10), (2, 10), (3, 4)]


def test_owner_adjusts_batch_sizes(session: Session, order: ProductionOrder) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, batch_sizes=[12, 12], default_batch_size=10, actor="owner")
    assert sorted(b.quantity for b in _batches(session, order, "H-S")) == [12, 12, 12, 12]


@pytest.mark.parametrize("sizes", [[10, 10], [24, 0], [25, -1], []])
def test_adjusted_sizes_must_sum_to_cut_quantity(
    session: Session, order: ProductionOrder, sizes: list[int]
) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    with pytest.raises(CuttingRefusedError) as err:
        record_cut(session, card, 24, batch_sizes=sizes, default_batch_size=10, actor="owner")
    assert err.value.key == "cut.error.batch_sizes"
    assert _batches(session, order, "H-S") == []


@pytest.mark.parametrize("qty", [-1, 0])
def test_negative_or_zero_cut_quantity_refused(
    session: Session, order: ProductionOrder, qty: int
) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    with pytest.raises(CuttingRefusedError) as err:
        record_cut(session, card, qty, default_batch_size=10, actor="owner")
    assert err.value.key == "cut.error.quantity"


def test_batches_can_be_redone_until_one_starts(session: Session, order: ProductionOrder) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, default_batch_size=10, actor="owner")
    record_cut(session, card, 20, batch_sizes=[20], default_batch_size=10, actor="owner")
    batches = _batches(session, order, "H-S")
    assert sorted(b.quantity for b in batches) == [20, 20]

    started = batches[0]
    punch(session, "C01", PunchKind.CARD_START, at=T0 + timedelta(hours=10), card_id=started.id)
    with pytest.raises(CuttingRefusedError) as err:
        record_cut(session, card, 18, default_batch_size=10, actor="owner")
    assert err.value.key == "cut.error.batches_started"


def test_order_goes_to_production_when_every_variant_is_cut(
    session: Session, order: ProductionOrder
) -> None:
    for sku, qty in (("H-S", 25), ("H-M", 8)):
        card = _card(session, order, sku)
        _cut(session, card)
        record_cut(session, card, qty, default_batch_size=10, actor="owner")
        if sku == "H-S":
            assert order.status is OrderStatus.CUTTING
    assert order.status is OrderStatus.IN_PRODUCTION


def test_cut_is_traced(session: Session, order: ProductionOrder) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, default_batch_size=10, actor="owner")
    ev = session.query(Event).filter_by(kind="cut.recorded").one()
    assert ev.payload["cut_quantity"] == 24
    assert ev.payload["batch_sizes"] == [10, 10, 4]
    assert ev.payload["replaced_card_ids"] == []
    created = session.query(Event).filter_by(kind="card.created", entity="card").all()
    batch_ids = {b.id for b in _batches(session, order, "H-S")}
    assert batch_ids <= {e.entity_id for e in created}
    assert set(ev.payload["created_card_ids"]) == batch_ids


def test_redoing_batches_traces_deleted_cards(session: Session, order: ProductionOrder) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, default_batch_size=10, actor="owner")
    first = {b.id for b in _batches(session, order, "H-S")}
    record_cut(session, card, 20, batch_sizes=[20], default_batch_size=10, actor="owner")
    deleted = {e.entity_id for e in session.query(Event).filter_by(kind="card.deleted")}
    assert deleted == first


def test_batches_in_a_plan_cannot_be_redone(session: Session, order: ProductionOrder) -> None:
    from atelier.models import Assignment, Plan, Worker

    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, default_batch_size=10, actor="owner")
    worker = session.query(Worker).filter_by(code="C01").one()
    batch = _batches(session, order, "H-S")[0]
    plan = Plan()
    plan.assignments.append(Assignment(card_id=batch.id, worker_id=worker.id, position=0))
    session.add(plan)
    session.flush()
    with pytest.raises(CuttingRefusedError) as err:
        record_cut(session, card, 20, batch_sizes=[20], default_batch_size=10, actor="owner")
    assert err.value.key == "cut.error.batches_planned"


def test_record_cut_refuses_a_batch_card(session: Session, order: ProductionOrder) -> None:
    card = _card(session, order, "H-S")
    _cut(session, card)
    record_cut(session, card, 24, default_batch_size=10, actor="owner")
    batch = _batches(session, order, "H-S")[0]
    with pytest.raises(CuttingRefusedError) as err:
        record_cut(session, batch, 5, default_batch_size=10, actor="owner")
    assert err.value.key == "cut.error.not_a_cut"
