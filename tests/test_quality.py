"""Pièces abîmées (tâche 4.1, ADR 0028) : à retoucher ou à jeter, notées avant l'envoi."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.home import build_home
from atelier.models import Defect, Event, OrderStatus, ProductionOrder
from atelier.quality import DefectCount, DefectRefusedError, record_defects
from atelier.shipments import (
    ShipmentRefusedError,
    complete_order_if_all_sent,
    defect_totals,
    good_pieces,
    send_shipment,
    validate_shipment,
)
from tests.test_delivery import L, M, Workshop


@pytest.fixture
def ws(session: Session) -> Workshop:
    workshop = Workshop(session)
    workshop.finish_variant(M)
    return workshop


def note(ws: Workshop, sku: str, *, rework: int = 0, scrap: int = 0, ready: int = 12) -> None:
    record_defects(
        ws.s,
        ws.order,
        {ws.variants[sku]: DefectCount(ready=ready, rework=rework, scrap=scrap)},
        actor="owner",
    )


def ship(ws: Workshop) -> None:
    send_shipment(ws.s, ws.shop, validate_shipment(ws.s, ws.order, actor="owner"), actor="owner")


def refused(ws: Workshop, **counts: int) -> str:
    with pytest.raises(DefectRefusedError) as err:
        note(ws, M, **counts)
    assert ws.s.scalars(select(Defect)).all() == []
    return err.value.key


def test_flagged_pieces_never_go_to_stock(ws: Workshop) -> None:
    note(ws, M, rework=2, scrap=1)
    assert ws.ready() == {M: 9}
    ship(ws)
    assert ws.shop.stock == {M: 9}
    assert ws.ready() == {}


def test_without_defect_every_finished_piece_is_good(ws: Workshop) -> None:
    ship(ws)
    assert ws.shop.stock == {M: 12}


def test_two_notes_add_up(ws: Workshop) -> None:
    note(ws, M, scrap=1)
    note(ws, M, rework=2, ready=11)
    totals = defect_totals(ws.s, ws.order)[ws.variants[M]]
    assert (totals.rework, totals.scrap) == (2, 1)
    assert ws.ready() == {M: 9}


def test_same_form_sent_twice_is_noted_once(ws: Workshop) -> None:
    note(ws, M, scrap=1)
    with pytest.raises(DefectRefusedError) as err:
        note(ws, M, scrap=1)  # le formulaire affichait encore 12 pièces prêtes
    assert err.value.key == "quality.error.changed"
    assert ws.ready() == {M: 11}


def test_wrong_counts_are_refused_and_nothing_is_written(ws: Workshop) -> None:
    assert refused(ws, rework=10, scrap=3) == "quality.error.too_many"
    assert refused(ws, rework=-1) == "quality.error.quantity"
    assert refused(ws) == "quality.error.empty"


def test_pieces_in_a_waiting_shipment_cannot_be_flagged(ws: Workshop) -> None:
    validate_shipment(ws.s, ws.order, actor="owner")
    assert refused(ws, scrap=1) == "quality.error.changed"


def test_one_wrong_variant_refuses_the_whole_note(ws: Workshop) -> None:
    ws.finish_variant(L)
    with pytest.raises(DefectRefusedError):
        record_defects(
            ws.s,
            ws.order,
            {
                ws.variants[M]: DefectCount(ready=12, rework=0, scrap=1),
                ws.variants[L]: DefectCount(ready=5, rework=0, scrap=6),
            },
            actor="owner",
        )
    assert ws.ready() == {M: 12, L: 5}


def test_refused_when_the_order_is_not_in_production(
    session: Session, order: ProductionOrder
) -> None:
    with pytest.raises(DefectRefusedError) as err:
        record_defects(
            session,
            order,
            {order.lines[0].variant_id: DefectCount(ready=0, rework=0, scrap=1)},
            actor="owner",
        )
    assert err.value.key == "quality.error.order_status"


def test_order_is_done_despite_scrapped_pieces(ws: Workshop) -> None:
    ws.finish_variant(L)
    note(ws, M, scrap=2)
    ship(ws)
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is True
    assert ws.shop.stock == {M: 10, L: 5}


def test_order_is_done_when_the_last_pieces_are_scrapped(ws: Workshop) -> None:
    ship(ws)
    ws.finish_variant(L)
    note(ws, L, scrap=5, ready=5)
    with pytest.raises(ShipmentRefusedError):
        validate_shipment(ws.s, ws.order, actor="owner")
    assert ws.order.status is OrderStatus.DONE  # rien à envoyer : terminé dès la saisie


def test_order_is_not_done_while_pieces_wait_for_rework(ws: Workshop) -> None:
    ws.finish_variant(L)
    note(ws, M, rework=1)
    ship(ws)
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is False


def test_progress_counts_only_good_pieces(ws: Workshop) -> None:
    note(ws, M, rework=2, scrap=1)
    assert good_pieces(ws.s, ws.order) == {ws.variants[M]: 9}
    assert build_home(ws.s, ws.at).orders[0].ready == 9


def test_note_is_traced_without_any_worker(ws: Workshop) -> None:
    note(ws, M, rework=2, scrap=1)
    event = ws.s.scalars(select(Event).where(Event.kind == "order.defects_recorded")).one()
    assert event.entity_id == ws.order.id
    assert event.payload == {"lines": {str(ws.variants[M]): {"rework": 2, "scrap": 1}}}
    assert "worker_id" not in Defect.__table__.columns
