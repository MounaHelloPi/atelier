"""Envois de stock d'un ordre : un `batch_id` par envoi, réutilisé au rejeu."""

import uuid

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import ProductionOrder, Shipment, ShipmentLine, ShipmentStatus, utcnow
from atelier.shop import ShopGateway, StockEntry, StockLine


def create_shipment(
    session: Session, order: ProductionOrder, quantities: dict[int, int], *, actor: str
) -> Shipment:
    """Prépare un envoi (variante -> quantité) ; l'identifiant est fixé ici, une fois."""
    if not quantities:
        raise ValueError("empty shipment")
    order_variants = {line.variant_id for line in order.lines}
    for variant_id, qty in quantities.items():
        if variant_id not in order_variants:
            raise ValueError(f"variant {variant_id} not in order {order.id}")
        if qty <= 0:
            raise ValueError("quantity must be positive")
    shipment = Shipment(order=order, batch_id=str(uuid.uuid4()))
    shipment.lines = [ShipmentLine(variant_id=v, quantity=q) for v, q in quantities.items()]
    session.add(shipment)
    session.flush()
    record_event(
        session,
        kind="shipment.created",
        entity="shipment",
        entity_id=shipment.id,
        actor=actor,
        payload={"order_id": order.id, "batch_id": shipment.batch_id},
    )
    return shipment


def send_shipment(session: Session, shop: ShopGateway, shipment: Shipment, *, actor: str) -> None:
    """Envoie (ou rejoue) l'envoi avec son `batch_id` d'origine."""
    entry = StockEntry(
        batch_id=shipment.batch_id,
        lines=[StockLine(sku=line.variant.sku, quantity=line.quantity) for line in shipment.lines],
    )
    result = shop.send_stock_entry(entry)
    if shipment.status is ShipmentStatus.SENT:
        return
    shipment.status = ShipmentStatus.SENT
    shipment.sent_at = utcnow()
    session.flush()
    record_event(
        session,
        kind="shipment.sent",
        entity="shipment",
        entity_id=shipment.id,
        actor=actor,
        payload={"batch_id": shipment.batch_id, "created": result.created},
    )
