from datetime import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.models import (
    Event,
    OrderLine,
    ProductionOrder,
    Shipment,
    ShipmentLine,
    ShipmentStatus,
    Variant,
)
from atelier.shipments import FrozenShipmentError, create_shipment, send_shipment
from atelier.shop import (
    FakeShop,
    ShopSkuNotFoundError,
    ShopUnavailableError,
    StockEntry,
    StockEntryConflictError,
)

SKU = "PANT-TEST-M"
SKU2 = "PANT-TEST-L"
AT = datetime(2026, 12, 1, 9, 0)


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(skus={SKU: "active", SKU2: "active", "OLD-1": "archived", "NEW-1": "draft"})


def _kinds(session: Session) -> list[str]:
    return [e.kind for e in session.scalars(select(Event).where(Event.entity == "shipment"))]


# --- Vérifier une référence -------------------------------------------------


@pytest.mark.parametrize("sku", [SKU, "OLD-1", "NEW-1"])
def test_existing_sku_is_accepted_whatever_the_article_status(shop: FakeShop, sku: str) -> None:
    assert shop.check_sku(sku).exists is True


def test_unknown_sku_is_refused(shop: FakeShop) -> None:
    result = shop.check_sku("NOPE")
    assert result.exists is False
    assert result.status is None


def test_unavailable_shop_raises(shop: FakeShop) -> None:
    shop.available = False
    with pytest.raises(ShopUnavailableError):
        shop.check_sku(SKU)


# --- Entrée de stock, adaptateur factice (forme du contrat) ------------------


def _entry(batch_id: str = "b-1", qty: int = 5, at: datetime = AT) -> StockEntry:
    return StockEntry(quantity=qty, batch_id=batch_id, entered_at=at)


def test_replay_with_same_sku_and_batch_id_adds_nothing(shop: FakeShop) -> None:
    first = shop.add_stock_entry(SKU, _entry())
    again = shop.add_stock_entry(SKU, _entry())
    assert (first.applied, again.applied) == (True, False)
    assert shop.stock[SKU] == 5


def test_same_batch_id_on_another_sku_is_a_distinct_entry(shop: FakeShop) -> None:
    shop.add_stock_entry(SKU, _entry())
    assert shop.add_stock_entry(SKU2, _entry()).applied is True


@pytest.mark.parametrize("other", [_entry(qty=6), _entry(at=datetime(2026, 12, 2))])
def test_same_key_with_other_quantity_or_date_is_a_conflict(
    shop: FakeShop, other: StockEntry
) -> None:
    shop.add_stock_entry(SKU, _entry())
    with pytest.raises(StockEntryConflictError):
        shop.add_stock_entry(SKU, other)
    assert shop.stock[SKU] == 5


def test_entry_on_unknown_sku_is_refused(shop: FakeShop) -> None:
    with pytest.raises(ShopSkuNotFoundError):
        shop.add_stock_entry("NOPE", _entry())


def test_stock_entry_rejects_non_positive_quantity() -> None:
    with pytest.raises(ValueError):
        _entry(qty=0)


# --- Envois d'un ordre --------------------------------------------------------


@pytest.fixture
def two_sku_order(session: Session, order: ProductionOrder) -> ProductionOrder:
    order.lines.append(OrderLine(variant=Variant(article=order.article, sku=SKU2), quantity=10))
    session.flush()
    return order


def _qty(order: ProductionOrder, n: int = 10) -> dict[int, int]:
    return {line.variant_id: n for line in order.lines}


def test_each_shipment_has_its_own_batch_id_and_an_order_can_have_several(
    session: Session, order: ProductionOrder
) -> None:
    a = create_shipment(session, order, _qty(order), actor="owner")
    b = create_shipment(session, order, _qty(order), actor="owner")
    assert a.batch_id != b.batch_id
    assert len(session.scalars(select(Shipment).where(Shipment.order_id == order.id)).all()) == 2


def test_partial_failure_stays_pending_and_replay_sends_only_missing_lines(
    session: Session, two_sku_order: ProductionOrder, shop: FakeShop
) -> None:
    shipment = create_shipment(session, two_sku_order, _qty(two_sku_order), actor="owner")
    shop.fail_on_skus = {SKU2}
    with pytest.raises(ShopUnavailableError):
        send_shipment(session, shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.PENDING
    sent = {line.variant.sku: line.sent_at is not None for line in shipment.lines}
    assert sent == {SKU: True, SKU2: False}

    shop.fail_on_skus = set()
    send_shipment(session, shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.SENT
    assert shop.stock == {SKU: 10, SKU2: 10}
    assert set(shop.entries) == {(SKU, shipment.batch_id), (SKU2, shipment.batch_id)}


def test_lost_response_replay_reuses_batch_id_and_date_and_adds_nothing(
    session: Session, order: ProductionOrder, shop: FakeShop
) -> None:
    shipment = create_shipment(session, order, _qty(order), actor="owner")
    # la boutique a reçu l'entrée mais l'atelier n'a pas eu la réponse
    shop.add_stock_entry(
        SKU, StockEntry(quantity=10, batch_id=shipment.batch_id, entered_at=shipment.entered_at)
    )
    send_shipment(session, shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.SENT
    assert shop.stock[SKU] == 10


def test_replaying_a_sent_shipment_is_traced_and_calls_nothing(
    session: Session, order: ProductionOrder, shop: FakeShop
) -> None:
    shipment = create_shipment(session, order, _qty(order, 3), actor="owner")
    send_shipment(session, shop, shipment, actor="owner")
    shop.available = False  # aucun appel attendu
    send_shipment(session, shop, shipment, actor="owner")
    assert _kinds(session) == [
        "shipment.created",
        "shipment.line_sent",
        "shipment.sent",
        "shipment.replayed",
    ]


def test_conflict_is_traced_and_shipment_stays_pending(
    session: Session, order: ProductionOrder, shop: FakeShop
) -> None:
    shipment = create_shipment(session, order, _qty(order), actor="owner")
    shop.add_stock_entry(SKU, StockEntry(quantity=1, batch_id=shipment.batch_id, entered_at=AT))
    with pytest.raises(StockEntryConflictError):
        send_shipment(session, shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.PENDING
    assert _kinds(session)[-1] == "shipment.conflict"


def test_shipment_lines_are_frozen_after_creation(
    session: Session, two_sku_order: ProductionOrder
) -> None:
    shipment = create_shipment(session, two_sku_order, _qty(two_sku_order), actor="owner")
    shipment.lines[0].quantity = 99
    with pytest.raises(FrozenShipmentError):
        session.flush()
    session.rollback()


def test_shipment_identity_is_frozen(session: Session, order: ProductionOrder) -> None:
    shipment = create_shipment(session, order, _qty(order), actor="owner")
    shipment.batch_id = "other"
    with pytest.raises(FrozenShipmentError):
        session.flush()
    session.rollback()


def test_no_line_can_be_added_after_creation(
    session: Session, two_sku_order: ProductionOrder
) -> None:
    first, second = (line.variant_id for line in two_sku_order.lines)
    shipment = create_shipment(session, two_sku_order, {first: 1}, actor="owner")
    session.add(ShipmentLine(shipment=shipment, variant_id=second, quantity=1))
    with pytest.raises(FrozenShipmentError):
        session.flush()
    session.rollback()


def test_no_line_can_be_removed_after_creation(
    session: Session, two_sku_order: ProductionOrder
) -> None:
    shipment = create_shipment(session, two_sku_order, _qty(two_sku_order), actor="owner")
    session.delete(shipment.lines[0])
    with pytest.raises(FrozenShipmentError):
        session.flush()
    session.rollback()


def test_shipment_refuses_variant_outside_order(session: Session, order: ProductionOrder) -> None:
    with pytest.raises(ValueError):
        create_shipment(session, order, {999: 1}, actor="owner")


def test_shipment_refuses_empty_or_non_positive(session: Session, order: ProductionOrder) -> None:
    with pytest.raises(ValueError):
        create_shipment(session, order, {}, actor="owner")
    with pytest.raises(ValueError):
        create_shipment(session, order, {order.lines[0].variant_id: 0}, actor="owner")
