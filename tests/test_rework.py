"""Retouche (tâche 4.2, ADR 0029) : carte du plan, résultat noté par la propriétaire, envois
partiels."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from atelier.home import build_home
from atelier.models import (
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderStatus,
    PunchKind,
    ReworkResult,
)
from atelier.planning.schemas import PlannedCard, PlanProposal, UnassignedCard
from atelier.planning.service import PlanRefusedError, build_snapshot, manual_plan, set_skills
from atelier.punch_view import build_punch_view
from atelier.punching import create_worker, find_worker, operation_time, punch
from atelier.quality import DefectCount, record_defects
from atelier.rework import ReworkRefusedError, create_rework, record_result, rework_cards
from atelier.shipments import (
    defect_totals,
    send_shipment,
    update_order_after_shipment,
    validate_shipment,
)
from tests.test_delivery import L, M, Workshop


@pytest.fixture
def ws(session) -> Workshop:  # type: ignore[no-untyped-def]
    """M : 12 pièces finies, dont 3 à retoucher. L : rien de commencé."""
    workshop = Workshop(session)
    workshop.finish_variant(M)
    note(workshop, M, ready=12, rework=3)
    return workshop


def note(ws: Workshop, sku: str, *, ready: int, rework: int = 0, scrap: int = 0) -> None:
    count = DefectCount(ready=ready, rework=rework, scrap=scrap)
    record_defects(ws.s, ws.order, {ws.variants[sku]: count}, actor="owner")


def op_id(ws: Workshop, code: str) -> int:
    return ws.s.scalars(select(Operation.id).where(Operation.code == code)).one()


def create(
    ws: Workshop, *, quantity: int = 3, waiting: int = 3, op: str = "FIN", minutes: int = 20
) -> Card:
    return create_rework(
        ws.s,
        ws.order,
        ws.variants[M],
        quantity=quantity,
        waiting=waiting,
        operation_id=op_id(ws, op),
        estimated_minutes=minutes,
        actor="owner",
    )


def ship(ws: Workshop) -> None:
    send_shipment(ws.s, ws.shop, validate_shipment(ws.s, ws.order, actor="owner"), actor="owner")
    update_order_after_shipment(ws.s, ws.order, actor="owner")


def refusal(call) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(ReworkRefusedError) as err:
        call()
    return err.value.key


# Créer la carte ----------------------------------------------------------------------
def test_card_has_the_operation_and_time_chosen_by_the_owner(ws: Workshop) -> None:
    card = create(ws, op="ASM", minutes=25)
    assert (card.kind, card.status, card.quantity) == (CardKind.REWORK, CardStatus.TODO, 3)
    assert card.operation is not None and card.operation.code == "ASM"
    assert card.estimated_minutes == 25 and card.batch_number is None


def test_pieces_can_be_split_between_two_cards(ws: Workshop) -> None:
    create(ws, quantity=1)
    create(ws, quantity=2, waiting=2, op="ASM")
    assert [c.quantity for c in rework_cards(ws.s, ws.order)] == [1, 2]
    assert defect_totals(ws.s, ws.order)[ws.variants[M]].waiting == 0


def test_same_form_sent_twice_makes_one_card(ws: Workshop) -> None:
    create(ws, quantity=1)
    assert refusal(lambda: create(ws, quantity=1)) == "rework.error.changed"
    assert len(rework_cards(ws.s, ws.order)) == 1


def test_wrong_input_is_refused_and_nothing_is_written(ws: Workshop) -> None:
    other = Operation(code="BRD", name="Broderie")
    ws.s.add(other)
    ws.s.flush()
    assert refusal(lambda: create(ws, quantity=4)) == "rework.error.quantity"
    assert refusal(lambda: create(ws, quantity=0)) == "rework.error.quantity"
    assert refusal(lambda: create(ws, minutes=0)) == "rework.error.minutes"
    assert refusal(lambda: create(ws, op="BRD")) == "rework.error.operation"
    assert rework_cards(ws.s, ws.order) == []


# Plan --------------------------------------------------------------------------------
def test_card_enters_the_plan_for_any_skilled_worker(ws: Workshop) -> None:
    card = create(ws)
    for code, ops in (("W1", {"FIN"}), ("W2", {"ASM"})):
        worker = (
            find_worker(ws.s, code)
            if code == "W1"
            else create_worker(ws.s, code, "Autre", actor="owner")
        )
        set_skills(ws.s, worker, {op_id(ws, o) for o in ops}, can_cut=False, actor="owner")
    punch(ws.s, "W2", PunchKind.ARRIVAL, at=ws._tick())
    view = next(c for c in build_snapshot(ws.s, ws.at, min_batches=5).cards if c.kind == "rework")
    assert (view.id, view.operation, view.estimated_minutes) == (card.id, "FIN", 20)
    assert view.step is None and view.batch_number is None

    asm, fin = ws.batches(L, "ASM")[0], ws.batches(L, "FIN")[0]

    def plan(worker: str) -> PlanProposal:
        return PlanProposal(
            assignments=[
                PlannedCard(card_id=asm.id, worker_code="W2", position=0),
                PlannedCard(card_id=fin.id, worker_code="W1", position=1),
                PlannedCard(card_id=card.id, worker_code=worker, position=2),
            ]
        )

    with pytest.raises(PlanRefusedError) as err:
        manual_plan(ws.s, plan("W2"), at=ws.at, min_batches=5, actor="owner")
    assert [v.code for v in err.value.violations] == ["skill"]
    manual_plan(ws.s, plan("W1"), at=ws.at, min_batches=5, actor="owner")


def test_forgotten_rework_refuses_the_plan(ws: Workshop) -> None:
    card = create(ws)
    set_skills(ws.s, find_worker(ws.s, "W1"), {op_id(ws, "FIN")}, can_cut=False, actor="owner")
    others = [
        UnassignedCard(card_id=c.id, reason="Personne")
        for op in ("ASM", "FIN")
        for c in ws.batches(L, op)
    ]
    with pytest.raises(PlanRefusedError) as err:
        manual_plan(
            ws.s,
            PlanProposal(assignments=[], unassigned=others),
            at=ws.at,
            min_batches=5,
            actor="owner",
        )
    assert ("forgotten", card.id) in [(v.code, v.card_id) for v in err.value.violations]


def test_batches_stay_in_the_plan_once_partially_delivered(ws: Workshop) -> None:
    ship(ws)
    assert ws.order.status is OrderStatus.PARTIALLY_DELIVERED
    kinds = [c.kind for c in build_snapshot(ws.s, ws.at, min_batches=5).cards]
    assert kinds == ["batch", "batch"]  # les deux opérations de L


def test_punch_screen_says_it_is_a_rework(ws: Workshop) -> None:
    card = create(ws)
    punch(ws.s, "W1", PunchKind.CARD_START, at=ws._tick(), card_id=card.id)
    view = build_punch_view(ws.s, find_worker(ws.s, "W1"), ws.at)
    assert view.card is not None and view.card.rework is True


def test_rework_time_never_changes_the_measured_time(ws: Workshop) -> None:
    def measured() -> int:
        return operation_time(
            ws.s, op_id(ws, "FIN"), estimated_seconds_per_piece=30, min_batches=1
        ).batches_measured

    before = measured()
    ws.finish(create(ws))
    assert measured() == before


# Résultat ----------------------------------------------------------------------------
def test_sellable_pieces_are_ready_and_the_others_are_scrapped(ws: Workshop) -> None:
    card = create(ws)
    ws.finish(card)
    assert ws.ready() == {M: 9}  # rien ne part avant l'avis de la propriétaire
    record_result(ws.s, card, sellable=2, actor="owner")
    assert ws.ready() == {M: 11}
    total = defect_totals(ws.s, ws.order)[ws.variants[M]]
    assert (total.rework, total.waiting, total.scrap) == (0, 0, 1)


def test_reworked_pieces_are_shipped_only_once(ws: Workshop) -> None:
    ship(ws)
    card = create(ws)
    ws.finish(card)
    record_result(ws.s, card, sellable=3, actor="owner")
    assert refusal(lambda: record_result(ws.s, card, sellable=3, actor="owner")) == (
        "rework.error.already"
    )
    ship(ws)
    assert ws.ready() == {}
    assert ws.shop.stock == {M: 12}


def test_result_waits_for_the_end_of_the_card(ws: Workshop) -> None:
    card = create(ws)
    assert refusal(lambda: record_result(ws.s, card, sellable=3, actor="owner")) == (
        "rework.error.not_finished"
    )


def test_result_cannot_exceed_the_card(ws: Workshop) -> None:
    card = create(ws)
    ws.finish(card)
    for sellable in (-1, 4):
        key = refusal(lambda n=sellable: record_result(ws.s, card, sellable=n, actor="owner"))
        assert key == "rework.error.result"
    assert ws.s.scalars(select(ReworkResult)).all() == []


def test_a_reworked_piece_can_be_damaged_again(ws: Workshop) -> None:
    card = create(ws)
    ws.finish(card)
    record_result(ws.s, card, sellable=3, actor="owner")
    note(ws, M, ready=12, rework=1)
    assert defect_totals(ws.s, ws.order)[ws.variants[M]].waiting == 1
    assert ws.ready() == {M: 11}


def test_result_leads_to_no_worker(ws: Workshop) -> None:
    card = create(ws)
    ws.finish(card)
    record_result(ws.s, card, sellable=2, actor="owner")
    assert {"card_id", "worker_id"}.isdisjoint(ReworkResult.__table__.columns.keys())
    event = ws.s.scalars(select(Event).where(Event.kind == "order.rework_recorded")).one()
    assert (event.entity, event.entity_id) == ("order", ws.order.id)
    assert event.payload == {"variant_id": ws.variants[M], "sellable": 2, "scrap": 1}


# États de l'ordre ----------------------------------------------------------------------
def test_order_is_partially_delivered_then_done(ws: Workshop) -> None:
    ship(ws)
    assert ws.order.status is OrderStatus.PARTIALLY_DELIVERED
    ws.finish_variant(L)
    ship(ws)
    assert ws.order.status is OrderStatus.PARTIALLY_DELIVERED  # 3 pièces à retoucher
    card = create(ws)
    ws.finish(card)
    record_result(ws.s, card, sellable=2, actor="owner")
    assert ws.order.status is OrderStatus.PARTIALLY_DELIVERED  # 2 pièces à envoyer
    ship(ws)
    assert ws.order.status is OrderStatus.DONE
    assert ws.shop.stock == {M: 11, L: 5}


def test_order_is_done_when_the_rework_saves_nothing(ws: Workshop) -> None:
    ws.finish_variant(L)
    ship(ws)
    card = create(ws)
    ws.finish(card)
    record_result(ws.s, card, sellable=0, actor="owner")
    assert ws.order.status is OrderStatus.DONE


def test_waiting_shipment_is_not_a_delivery(ws: Workshop) -> None:
    validate_shipment(ws.s, ws.order, actor="owner")
    update_order_after_shipment(ws.s, ws.order, actor="owner")
    assert ws.order.status is OrderStatus.IN_PRODUCTION


# Accueil -------------------------------------------------------------------------------
def test_home_says_what_the_owner_must_do(ws: Workshop) -> None:
    def kinds() -> list[str]:
        return [d.kind for d in build_home(ws.s, ws.at + timedelta(minutes=1)).decisions]

    assert kinds() == ["ship"]
    ship(ws)
    assert kinds() == ["rework"]
    card = create(ws)
    assert kinds() == []
    ws.finish(card)
    assert kinds() == ["rework_result"]
    record_result(ws.s, card, sellable=3, actor="owner")
    assert kinds() == ["ship"]
