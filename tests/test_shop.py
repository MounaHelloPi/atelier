import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.models import Event, ProductionOrder, Shipment, ShipmentStatus
from atelier.shipments import create_shipment, send_shipment
from atelier.shop import (
    FakeShop,
    ShopUnavailableError,
    StockEntry,
    StockEntryConflictError,
    StockLine,
)

SKU = "PANT-TEST-M"


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(skus={SKU: "active", "OLD-1": "archived", "NEW-1": "draft"})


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


# --- Entrée de stock, adaptateur factice ------------------------------------


def _entry(batch_id: str, qty: int = 5) -> StockEntry:
    return StockEntry(batch_id=batch_id, lines=[StockLine(sku=SKU, quantity=qty)])


def test_replay_with_same_batch_id_adds_nothing(shop: FakeShop) -> None:
    first = shop.send_stock_entry(_entry("b-1"))
    again = shop.send_stock_entry(_entry("b-1"))
    assert first.created is True
    assert again.created is False
    assert shop.stock[SKU] == 5


def test_same_batch_id_with_other_content_is_a_conflict(shop: FakeShop) -> None:
    shop.send_stock_entry(_entry("b-1", 5))
    with pytest.raises(StockEntryConflictError):
        shop.send_stock_entry(_entry("b-1", 6))
    assert shop.stock[SKU] == 5


def test_stock_entry_rejects_non_positive_quantity() -> None:
    with pytest.raises(ValueError):
        StockLine(sku=SKU, quantity=0)


# --- Envois d'un ordre --------------------------------------------------------


def test_each_shipment_has_its_own_batch_id_and_an_order_can_have_several(
    session: Session, order: ProductionOrder
) -> None:
    line = order.lines[0]
    a = create_shipment(session, order, {line.variant_id: 10}, actor="owner")
    b = create_shipment(session, order, {line.variant_id: 10}, actor="owner")
    assert a.batch_id != b.batch_id
    assert len(session.scalars(select(Shipment).where(Shipment.order_id == order.id)).all()) == 2


def test_resend_reuses_the_same_batch_id_and_adds_nothing(
    session: Session, order: ProductionOrder, shop: FakeShop
) -> None:
    shipment = create_shipment(session, order, {order.lines[0].variant_id: 10}, actor="owner")
    send_shipment(session, shop, shipment, actor="owner")
    batch_id = shipment.batch_id
    shipment.status = ShipmentStatus.PENDING  # ex. réponse perdue : on rejoue
    send_shipment(session, shop, shipment, actor="owner")
    assert shipment.batch_id == batch_id
    assert shipment.status is ShipmentStatus.SENT
    assert shop.stock[SKU] == 10
    assert list(shop.entries) == [batch_id]


def test_failed_send_stays_pending_and_can_be_replayed(
    session: Session, order: ProductionOrder, shop: FakeShop
) -> None:
    shipment = create_shipment(session, order, {order.lines[0].variant_id: 4}, actor="owner")
    shop.available = False
    with pytest.raises(ShopUnavailableError):
        send_shipment(session, shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.PENDING
    shop.available = True
    send_shipment(session, shop, shipment, actor="owner")
    assert shipment.status is ShipmentStatus.SENT
    assert shop.stock[SKU] == 4


def test_shipment_writes_events(session: Session, order: ProductionOrder, shop: FakeShop) -> None:
    shipment = create_shipment(session, order, {order.lines[0].variant_id: 3}, actor="owner")
    send_shipment(session, shop, shipment, actor="owner")
    kinds = [e.kind for e in session.scalars(select(Event).where(Event.entity == "shipment"))]
    assert kinds == ["shipment.created", "shipment.sent"]


def test_shipment_refuses_variant_outside_order(session: Session, order: ProductionOrder) -> None:
    with pytest.raises(ValueError):
        create_shipment(session, order, {999: 1}, actor="owner")


def test_shipment_refuses_empty_or_non_positive(session: Session, order: ProductionOrder) -> None:
    with pytest.raises(ValueError):
        create_shipment(session, order, {}, actor="owner")
    with pytest.raises(ValueError):
        create_shipment(session, order, {order.lines[0].variant_id: 0}, actor="owner")
