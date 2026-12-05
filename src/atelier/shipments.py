"""Envois de stock d'un ordre.

Un envoi a un `batch_id` et une date d'entrée fixés à sa création ; ses lignes sont
figées. Chaque ligne part en une entrée par SKU (contrat). Un envoi reste « en
attente » tant que toutes ses lignes ne sont pas passées ; un rejeu n'envoie que
les lignes manquantes, avec le même `batch_id` et la même date.
"""

import uuid

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, UOWTransaction

from atelier.events import record_event
from atelier.models import (
    ProductionOrder,
    Shipment,
    ShipmentLine,
    ShipmentStatus,
    utcnow,
)
from atelier.shop import ShopGateway, StockEntry, StockEntryConflictError

_FROZEN_SHIPMENT = ("order_id", "batch_id", "entered_at")
_FROZEN_LINE = ("shipment_id", "variant_id", "quantity")


class FrozenShipmentError(RuntimeError):
    pass


def create_shipment(
    session: Session, order: ProductionOrder, quantities: dict[int, int], *, actor: str
) -> Shipment:
    """Prépare un envoi (variante -> quantité) ; identifiant et date fixés ici, une fois."""
    if not quantities:
        raise ValueError("empty shipment")
    order_variants = {line.variant_id for line in order.lines}
    for variant_id, qty in quantities.items():
        if variant_id not in order_variants:
            raise ValueError(f"variant {variant_id} not in order {order.id}")
        if qty <= 0:
            raise ValueError("quantity must be positive")
    shipment = Shipment(order=order, batch_id=str(uuid.uuid4()), entered_at=utcnow())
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
    """Envoie (ou rejoue) les lignes non encore passées, avec le `batch_id` d'origine."""
    if shipment.status is ShipmentStatus.SENT:
        record_event(
            session,
            kind="shipment.replayed",
            entity="shipment",
            entity_id=shipment.id,
            actor=actor,
            payload={"batch_id": shipment.batch_id},
        )
        session.flush()
        return
    for line in shipment.lines:
        if line.sent_at is not None:
            continue
        sku = line.variant.sku
        entry = StockEntry(
            quantity=line.quantity, batch_id=shipment.batch_id, entered_at=shipment.entered_at
        )
        try:
            result = shop.add_stock_entry(sku, entry)
        except StockEntryConflictError:
            record_event(
                session,
                kind="shipment.conflict",
                entity="shipment",
                entity_id=shipment.id,
                actor=actor,
                payload={"batch_id": shipment.batch_id, "sku": sku},
            )
            session.flush()
            raise
        line.sent_at = utcnow()
        record_event(
            session,
            kind="shipment.line_sent",
            entity="shipment",
            entity_id=shipment.id,
            actor=actor,
            payload={"batch_id": shipment.batch_id, "sku": sku, "applied": result.applied},
        )
        session.flush()
    shipment.status = ShipmentStatus.SENT
    shipment.sent_at = utcnow()
    record_event(
        session,
        kind="shipment.sent",
        entity="shipment",
        entity_id=shipment.id,
        actor=actor,
        payload={"batch_id": shipment.batch_id},
    )
    session.flush()


def _changed(obj: object, attrs: tuple[str, ...]) -> bool:
    state = inspect(obj)
    return any(state.attrs[a].history.has_changes() for a in attrs)


@event.listens_for(Session, "before_flush")
def _freeze_shipments(session: Session, _ctx: UOWTransaction, _instances: object) -> None:
    for obj in session.deleted:
        if isinstance(obj, Shipment | ShipmentLine):
            raise FrozenShipmentError("shipment is frozen")
    for obj in session.dirty:
        if isinstance(obj, Shipment) and _changed(obj, _FROZEN_SHIPMENT):
            raise FrozenShipmentError("shipment is frozen")
        if isinstance(obj, ShipmentLine) and _changed(obj, _FROZEN_LINE):
            raise FrozenShipmentError("shipment line is frozen")
    for obj in session.new:
        if isinstance(obj, ShipmentLine) and obj.shipment not in session.new:
            raise FrozenShipmentError("shipment lines are fixed at creation")
