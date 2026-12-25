"""Fin d'ordre et stock (tâche 1.8) : pièces prêtes, envoi validé, ordre terminé, rejeu."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.cutting import cutting_cards, record_cut
from atelier.models import (
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderStatus,
    ProductionOrder,
    PunchKind,
    ShipmentStatus,
)
from atelier.orders import StepInput, create_article, create_order, launch_order, save_tech_sheet
from atelier.punching import create_worker, punch
from atelier.shipments import (
    ShipmentRefusedError,
    complete_order_if_all_sent,
    keep_unknown_pieces,
    kept_pieces,
    pending_shipment,
    ready_to_ship,
    send_and_update,
    send_shipment,
    validate_shipment,
)
from atelier.shop import FakeShop, ShopRateLimitedError, ShopUnavailableError

M, L = "ROBE-TEST-M", "ROBE-TEST-L"
T0 = datetime(2027, 1, 4, 8, 0)


class Workshop:
    """Un ordre de 2 variantes (12 M, 5 L), deux opérations, lots de 10 : M = 10 + 2, L = 5."""

    def __init__(
        self,
        session: Session,
        shop: FakeShop | None = None,
        cuts: dict[str, list[int]] | None = None,
    ) -> None:
        """`cuts` : lots coupés par SKU, quand la coupe ne donne pas la quantité commandée."""
        self.s = session
        self.shop = shop if shop is not None else FakeShop({M: "active", L: "archived"})
        self.at = T0
        asm, fin = Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")
        session.add_all([asm, fin])
        article = create_article(session, "Robe", actor="owner")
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
        self.order = create_order(
            session, self.shop, article, {M: 12, L: 5}, date(2027, 1, 20), actor="owner"
        )
        launch_order(session, self.order, actor="owner")
        create_worker(session, "W1", "Prénom", actor="owner")
        punch(session, "W1", PunchKind.ARRIVAL, at=self._tick())
        for cut in cutting_cards(session, self.order):
            self.finish(cut)
            sizes = (cuts or {}).get(cut.variant.sku if cut.variant else "")
            quantity = sum(sizes) if sizes else cut.quantity
            record_cut(
                session, cut, quantity, batch_sizes=sizes, default_batch_size=10, actor="owner"
            )
        self.variants = {line.variant.sku: line.variant_id for line in self.order.lines}

    def _tick(self) -> datetime:
        self.at += timedelta(minutes=1)
        return self.at

    def finish(self, card: Card) -> None:
        punch(self.s, "W1", PunchKind.CARD_START, at=self._tick(), card_id=card.id)
        punch(self.s, "W1", PunchKind.CARD_END, at=self._tick(), card_id=card.id)

    def batches(self, sku: str, op: str) -> list[Card]:
        return [
            c
            for c in self.s.scalars(
                select(Card).where(Card.order_id == self.order.id, Card.kind == CardKind.BATCH)
            )
            if c.variant and c.variant.sku == sku and c.operation and c.operation.code == op
        ]

    def finish_variant(self, sku: str) -> None:
        for op in ("ASM", "FIN"):
            for card in self.batches(sku, op):
                self.finish(card)

    def ready(self) -> dict[str, int]:
        by_id = {v: k for k, v in self.variants.items()}
        return {by_id[v]: q for v, q in ready_to_ship(self.s, self.order).items()}


@pytest.fixture
def ws(session: Session) -> Workshop:
    return Workshop(session)


def _kinds(session: Session) -> list[str]:
    return [e.kind for e in session.scalars(select(Event).where(Event.entity == "shipment"))]


# Pièces prêtes ---------------------------------------------------------------------
def test_order_is_in_production_after_the_cuts(ws: Workshop) -> None:
    assert ws.order.status is OrderStatus.IN_PRODUCTION
    assert ws.ready() == {}


def test_only_pieces_past_the_last_operation_are_ready(ws: Workshop) -> None:
    for card in ws.batches(M, "ASM"):
        ws.finish(card)
    assert ws.ready() == {}  # assemblées, pas finies
    first_fin = ws.batches(M, "FIN")[0]
    ws.finish(first_fin)
    assert ws.ready() == {M: first_fin.quantity}


def test_pieces_already_in_a_shipment_are_not_ready_again(ws: Workshop) -> None:
    ws.finish_variant(M)
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    assert {line.quantity for line in shipment.lines} == {12}
    assert ws.ready() == {}  # même tant que l'envoi est en attente


# Envoi validé par la propriétaire -----------------------------------------------
def test_validated_shipment_is_sent_through_the_shop_interface(ws: Workshop) -> None:
    ws.finish_variant(M)
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    send_shipment(ws.s, ws.shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.SENT
    assert ws.shop.stock == {M: 12}


def test_nothing_ready_means_no_shipment(ws: Workshop) -> None:
    with pytest.raises(ShipmentRefusedError) as err:
        validate_shipment(ws.s, ws.order, actor="owner")
    assert err.value.key == "shipment.error.nothing_ready"


def test_a_pending_shipment_must_be_replayed_before_a_new_one(ws: Workshop) -> None:
    ws.finish_variant(M)
    validate_shipment(ws.s, ws.order, actor="owner")
    ws.finish_variant(L)
    with pytest.raises(ShipmentRefusedError) as err:
        validate_shipment(ws.s, ws.order, actor="owner")
    assert err.value.key == "shipment.error.pending"


def test_shipment_refused_before_production(session: Session, order: ProductionOrder) -> None:
    assert order.status is OrderStatus.DRAFT
    with pytest.raises(ShipmentRefusedError) as err:
        validate_shipment(session, order, actor="owner")
    assert err.value.key == "shipment.error.order_status"


# Ordre terminé quand toutes ses pièces sont envoyées ---------------------------------
def test_order_is_done_only_when_all_its_pieces_are_sent(ws: Workshop) -> None:
    ws.finish_variant(M)
    send_shipment(ws.s, ws.shop, validate_shipment(ws.s, ws.order, actor="owner"), actor="owner")
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is False
    assert ws.order.status is OrderStatus.IN_PRODUCTION

    ws.finish_variant(L)
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is False  # en attente
    send_shipment(ws.s, ws.shop, shipment, actor="owner")
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is True
    assert ws.order.status is OrderStatus.DONE
    assert ws.shop.stock == {M: 12, L: 5}


def test_order_is_not_done_while_a_batch_is_unfinished(ws: Workshop) -> None:
    ws.finish_variant(M)
    ws.finish_variant(L)
    # Lot d'une opération intermédiaire encore à faire : l'ordre n'est pas fini.
    late = Card(
        order=ws.order,
        kind=CardKind.BATCH,
        operation=ws.batches(M, "ASM")[0].operation,
        variant=ws.batches(M, "ASM")[0].variant,
        batch_number=99,
        quantity=1,
        status=CardStatus.TODO,
    )
    ws.s.add(late)
    ws.s.flush()
    send_shipment(ws.s, ws.shop, validate_shipment(ws.s, ws.order, actor="owner"), actor="owner")
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is False


# Rejeu sans doublon --------------------------------------------------------------
def test_replay_after_shop_failure_adds_no_duplicate(ws: Workshop) -> None:
    ws.finish_variant(M)
    ws.finish_variant(L)
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    ws.shop.fail_on_skus = {L}
    with pytest.raises(ShopUnavailableError):
        send_shipment(ws.s, ws.shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.PENDING
    assert pending_shipment(ws.s, ws.order) is shipment
    ws.shop.fail_on_skus = set()
    send_shipment(ws.s, ws.shop, shipment, actor="owner")
    send_shipment(ws.s, ws.shop, shipment, actor="owner")  # rejeu d'un envoi déjà passé
    assert ws.shop.stock == {M: 12, L: 5}
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is True
    assert "shipment.deferred" in _kinds(ws.s)
    assert "shipment.replayed" in _kinds(ws.s)


def test_pieces_unknown_to_the_shop_wait_without_stopping_the_others(ws: Workshop) -> None:
    """ADR 0064 : la boutique ne connaît pas encore le M ; le L part, le M attend."""
    ws.finish_variant(M)
    ws.finish_variant(L)
    del ws.shop.skus[M]
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    failure = send_and_update(ws.s, ws.shop, shipment, actor="owner")
    assert failure == ("shipment.error.unknown_sku", {"skus": M})
    assert shipment.status is ShipmentStatus.PENDING and ws.shop.stock == {L: 5}
    assert "shipment.unknown_skus" in _kinds(ws.s)
    ws.shop.skus[M] = "active"  # créé dans la boutique, puis « Renvoyer »
    assert send_and_update(ws.s, ws.shop, shipment, actor="owner") is None
    assert ws.shop.stock == {M: 12, L: 5} and ws.order.status is OrderStatus.DONE


def test_unknown_pieces_kept_at_the_workshop_end_the_order(ws: Workshop) -> None:
    """Décision du 25 décembre 2026 (ADR 0064) : le M n'ira pas en boutique, l'ordre se termine."""
    ws.finish_variant(M)
    ws.finish_variant(L)
    del ws.shop.skus[M]
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    assert shipment is not None
    keep_unknown_pieces(ws.s, shipment, actor="owner")  # pas encore essayé : rien à garder
    assert shipment.status is ShipmentStatus.PENDING
    send_and_update(ws.s, ws.shop, shipment, actor="owner")
    for _ in range(2):  # un double clic ne change rien
        keep_unknown_pieces(ws.s, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.SENT and ws.order.status is OrderStatus.DONE
    assert ws.shop.stock == {L: 5} and sum(kept_pieces(ws.s, ws.order).values()) == 12
    assert _kinds(ws.s).count("shipment.pieces_kept") == 1
    ws.shop.skus[M] = "active"  # créé plus tard : les pièces gardées ne partent pas
    send_and_update(ws.s, ws.shop, shipment, actor="owner")
    assert ws.shop.stock == {L: 5}


def test_nothing_sent_and_everything_kept(ws: Workshop) -> None:
    ws.finish_variant(M)
    ws.shop.skus.clear()
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    assert shipment is not None
    send_and_update(ws.s, ws.shop, shipment, actor="owner")
    keep_unknown_pieces(ws.s, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.KEPT and shipment.sent_at is None
    assert ws.order.status is OrderStatus.IN_PRODUCTION  # le L reste à finir, rien n'est livré
    assert ready_to_ship(ws.s, ws.order) == {}
    ws.finish_variant(L)
    ws.shop.skus[L] = "active"
    second = validate_shipment(ws.s, ws.order, actor="owner")
    assert second is not None
    assert send_and_update(ws.s, ws.shop, second, actor="owner") is None
    assert ws.order.status is OrderStatus.DONE and ws.shop.stock == {L: 5}


def test_a_line_waiting_for_the_shop_stays_when_the_unknown_is_kept(ws: Workshop) -> None:
    ws.finish_variant(M)
    ws.finish_variant(L)
    del ws.shop.skus[M]
    ws.shop.fail_on_skus = {L}
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    assert shipment is not None
    send_and_update(ws.s, ws.shop, shipment, actor="owner")
    keep_unknown_pieces(ws.s, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.PENDING
    ws.shop.fail_on_skus = set()
    assert send_and_update(ws.s, ws.shop, shipment, actor="owner") is None
    assert ws.shop.stock == {L: 5} and ws.order.status is OrderStatus.DONE


def test_rate_limited_shop_keeps_the_shipment_pending(ws: Workshop) -> None:
    ws.finish_variant(M)
    shipment = validate_shipment(ws.s, ws.order, actor="owner")
    ws.shop.throttle(count=1, retry_after=7)
    with pytest.raises(ShopRateLimitedError) as err:
        send_shipment(ws.s, ws.shop, shipment, actor="owner")
    assert err.value.retry_after == 7
    assert shipment.status is ShipmentStatus.PENDING and ws.shop.stock == {}
    deferred = ws.s.scalars(select(Event).where(Event.kind == "shipment.deferred")).one()
    assert deferred.payload["retry_after"] == 7
    send_shipment(ws.s, ws.shop, shipment, actor="owner")
    assert ws.shop.stock == {M: 12}


def test_done_order_events_are_traced(ws: Workshop) -> None:
    ws.finish_variant(M)
    ws.finish_variant(L)
    send_shipment(ws.s, ws.shop, validate_shipment(ws.s, ws.order, actor="owner"), actor="owner")
    complete_order_if_all_sent(ws.s, ws.order, actor="owner")
    changes = ws.s.scalars(select(Event).where(Event.kind == "order.status_changed")).all()
    assert changes[-1].payload.get("to") == OrderStatus.DONE.value
    assert "shipment.validated" in _kinds(ws.s)
