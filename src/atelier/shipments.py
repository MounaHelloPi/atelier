"""Envois de stock d'un ordre.

Un envoi a un `batch_id` et une date d'entrée fixés à sa création ; ses lignes sont
figées. Chaque ligne part en une entrée par SKU (contrat). Un envoi reste « en
attente » tant que toutes ses lignes ne sont pas passées ; un rejeu n'envoie que
les lignes manquantes, avec le même `batch_id` et la même date.

Fin d'ordre (tâche 1.8) : une pièce est prête quand son lot a fini la dernière opération
de l'ordre ; la propriétaire valide un envoi de toutes les pièces prêtes ; l'ordre est
terminé quand tous ses lots sont finis et toutes leurs pièces envoyées.

Pièces abîmées (tâche 4.1, ADR 0028) : une pièce à retoucher ou à jeter n'est jamais prête.
Une pièce jetée n'est plus attendue ; une pièce à retoucher empêche de terminer l'ordre.

Envois partiels (tâche 4.2, ADR 0029) : dès qu'un envoi est passé et qu'il reste des pièces à
finir, à retoucher ou à envoyer, l'ordre est « partiellement livré ».

Surplus de coupe (décision du 13 décembre 2026) : quand les pièces prêtes dépassent ce qui
reste de la commande, la propriétaire choisit d'envoyer la commande seule ou tout. Le surplus
gardé reste à l'atelier, n'est plus proposé et ne retient pas l'ordre.
"""

import uuid
from collections import Counter
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session, UOWTransaction

from atelier.events import record_event
from atelier.models import (
    PRODUCING,
    Card,
    CardKind,
    CardStatus,
    Defect,
    KeptPiece,
    OrderStatus,
    ProductionOrder,
    ReworkResult,
    Shipment,
    ShipmentLine,
    ShipmentStatus,
    utcnow,
)
from atelier.shop import (
    ShopGateway,
    ShopRateLimitedError,
    ShopSkuNotFoundError,
    ShopUnavailableError,
    StockEntry,
    StockEntryConflictError,
)
from atelier.states import transition_order

_FROZEN_SHIPMENT = ("order_id", "batch_id", "entered_at")
_FROZEN_LINE = ("shipment_id", "variant_id", "quantity")


class FrozenShipmentError(RuntimeError):
    pass


class ShipmentRefusedError(ValueError):
    """Envoi impossible ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def create_shipment(
    session: Session,
    order: ProductionOrder,
    quantities: dict[int, int],
    *,
    actor: str,
    batch_id: str | None = None,
) -> Shipment:
    """Prépare un envoi (variante -> quantité) ; identifiant et date fixés ici, une fois.
    `batch_id` : donné seulement par la semaine de démo, toujours identique."""
    if not quantities:
        raise ValueError("empty shipment")
    order_variants = {line.variant_id for line in order.lines}
    for variant_id, qty in quantities.items():
        if variant_id not in order_variants:
            raise ValueError(f"variant {variant_id} not in order {order.id}")
        if qty <= 0:
            raise ValueError("quantity must be positive")
    shipment = Shipment(order=order, batch_id=batch_id or str(uuid.uuid4()), entered_at=utcnow())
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
    """Envoie (ou rejoue) les lignes non encore passées, avec le `batch_id` d'origine.
    Une référence que la boutique ne connaît pas encore n'arrête pas les autres : sa ligne
    attend, et l'erreur est levée à la fin (ADR 0064)."""
    if shipment.status is not ShipmentStatus.PENDING:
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
    unknown: list[str] = []
    for line in shipment.waiting_lines:
        sku = line.variant.sku
        entry = StockEntry(
            quantity=line.quantity, batch_id=shipment.batch_id, entered_at=shipment.entered_at
        )
        try:
            result = shop.add_stock_entry(sku, entry)
        except ShopSkuNotFoundError:
            line.unknown_at = utcnow()
            unknown.append(sku)
            continue
        except ShopUnavailableError as exc:
            # Boutique injoignable ou débit dépassé : rien n'est passé pour cette ligne,
            # l'envoi reste en attente avec son `batch_id`, à rejouer.
            retry = exc.retry_after if isinstance(exc, ShopRateLimitedError) else None
            record_event(
                session,
                kind="shipment.deferred",
                entity="shipment",
                entity_id=shipment.id,
                actor=actor,
                payload={"batch_id": shipment.batch_id, "sku": sku, "retry_after": retry},
            )
            session.flush()
            raise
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
        line.sent_at, line.unknown_at = utcnow(), None
        record_event(
            session,
            kind="shipment.line_sent",
            entity="shipment",
            entity_id=shipment.id,
            actor=actor,
            payload={"batch_id": shipment.batch_id, "sku": sku, "applied": result.applied},
        )
        session.flush()
    if unknown:
        record_event(
            session,
            kind="shipment.unknown_skus",
            entity="shipment",
            entity_id=shipment.id,
            actor=actor,
            payload={"batch_id": shipment.batch_id, "skus": unknown},
        )
        session.flush()
        raise ShopSkuNotFoundError(*unknown)
    _close_shipment(session, shipment, actor=actor)


def _close_shipment(session: Session, shipment: Shipment, *, actor: str) -> None:
    """Plus aucune ligne en attente : reçu par la boutique, ou tout gardé à l'atelier."""
    if not shipment.sent_lines:
        shipment.status = ShipmentStatus.KEPT
        session.flush()
        return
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


def keep_unknown_pieces(session: Session, shipment: Shipment, *, actor: str) -> None:
    """La propriétaire garde à l'atelier les pièces que la boutique ne connaît pas : elles ne
    partiront plus et ne retiennent plus l'ordre (décision du 25 décembre 2026, ADR 0064).
    Sans effet s'il n'y en a pas, par exemple au deuxième clic."""
    lines = shipment.unknown_lines
    if not lines:
        return
    for line in lines:
        line.kept_at = utcnow()
    record_event(
        session,
        kind="shipment.pieces_kept",
        entity="shipment",
        entity_id=shipment.id,
        actor=actor,
        payload={
            "batch_id": shipment.batch_id,
            "kept": {line.variant.sku: line.quantity for line in lines},
        },
    )
    session.flush()
    if not shipment.waiting_lines:
        _close_shipment(session, shipment, actor=actor)
    update_order_after_shipment(session, shipment.order, actor=actor)


# Fin d'ordre -------------------------------------------------------------------------
def _batches(session: Session, order: ProductionOrder) -> list[Card]:
    return list(
        session.scalars(select(Card).where(Card.order_id == order.id, Card.kind == CardKind.BATCH))
    )


def finished_pieces(session: Session, order: ProductionOrder) -> dict[int, int]:
    """Pièces par variante dont le lot a fini la dernière opération de l'ordre."""
    if not order.steps:
        return {}
    last = max(order.steps, key=lambda st: st.position).operation_id
    done: Counter[int] = Counter()
    for card in _batches(session, order):
        if (
            card.operation_id == last
            and card.status is CardStatus.DONE
            and card.variant_id is not None
        ):
            done[card.variant_id] += card.quantity
    return dict(done)


@dataclass(frozen=True)
class DefectTotal:
    """`rework` : pas encore vendables ni jetées ; `waiting` : parmi elles, sans carte de
    retouche ; `scrap` : jetées, tout de suite ou après une retouche."""

    rework: int = 0
    scrap: int = 0
    waiting: int = 0


def defect_totals(session: Session, order: ProductionOrder) -> dict[int, DefectTotal]:
    """Pièces abîmées par variante, toutes saisies confondues."""
    rework: Counter[int] = Counter()
    scrap: Counter[int] = Counter()
    planned: Counter[int] = Counter()
    for d in session.scalars(
        select(Defect).where(Defect.order_id == order.id, Defect.cancelled_at.is_(None))
    ):
        rework[d.variant_id] += d.rework
        scrap[d.variant_id] += d.scrap
    waiting = Counter(rework)
    for card in session.scalars(
        select(Card).where(Card.order_id == order.id, Card.kind == CardKind.REWORK)
    ):
        if card.variant_id is not None:
            planned[card.variant_id] += card.quantity
    for r in session.scalars(select(ReworkResult).where(ReworkResult.order_id == order.id)):
        rework[r.variant_id] -= r.sellable + r.scrap
        scrap[r.variant_id] += r.scrap
    return {v: DefectTotal(rework[v], scrap[v], waiting[v] - planned[v]) for v in rework}


def good_pieces(session: Session, order: ProductionOrder) -> dict[int, int]:
    """Pièces finies, sans celles à retoucher ni à jeter (envoyées ou non)."""
    defects = defect_totals(session, order)
    good = {}
    for variant_id, quantity in finished_pieces(session, order).items():
        bad = defects.get(variant_id, DefectTotal())
        good[variant_id] = quantity - bad.rework - bad.scrap
    return good


def _shipped(order_shipments: list[Shipment], *, sent_only: bool) -> Counter[int]:
    """Pièces mises dans un envoi, y compris celles gardées faute d'être connues de la boutique :
    elles ne sont plus à envoyer. `sent_only` : sans les envois en attente."""
    total: Counter[int] = Counter()
    for shipment in order_shipments:
        if sent_only and shipment.status is ShipmentStatus.PENDING:
            continue
        for line in shipment.lines:
            total[line.variant_id] += line.quantity
    return total


def _shipments(session: Session, order: ProductionOrder) -> list[Shipment]:
    return list(
        session.scalars(select(Shipment).where(Shipment.order_id == order.id).order_by(Shipment.id))
    )


def _kept(session: Session, order: ProductionOrder) -> Counter[int]:
    kept: Counter[int] = Counter()
    for piece in session.scalars(select(KeptPiece).where(KeptPiece.order_id == order.id)):
        kept[piece.variant_id] += piece.quantity
    return kept


def ready_to_ship(session: Session, order: ProductionOrder) -> dict[int, int]:
    """Pièces bonnes pas encore mises dans un envoi (en attente ou passé) ni gardées."""
    shipped = _shipped(_shipments(session, order), sent_only=False)
    kept = _kept(session, order)
    ready = {v: q - shipped[v] - kept[v] for v, q in good_pieces(session, order).items()}
    return {v: q for v, q in ready.items() if q > 0}


def surplus(session: Session, order: ProductionOrder) -> dict[int, int]:
    """Pièces prêtes au-delà de ce qui reste à envoyer de la commande, par variante."""
    shipped = _shipped(_shipments(session, order), sent_only=False)
    ordered = {line.variant_id: line.quantity for line in order.lines}
    extra = {
        v: min(q, shipped[v] + q - ordered.get(v, 0))
        for v, q in ready_to_ship(session, order).items()
    }
    return {v: q for v, q in extra.items() if q > 0}


def kept_pieces(session: Session, order: ProductionOrder) -> dict[int, int]:
    """Surplus de coupe et pièces inconnues de la boutique, restés à l'atelier."""
    kept = _kept(session, order)
    for shipment in _shipments(session, order):
        for line in shipment.lines:
            if line.kept_at is not None:
                kept[line.variant_id] += line.quantity
    return dict(kept)


class ShipmentChoice(StrEnum):
    """Choix de la propriétaire quand les pièces prêtes dépassent la commande."""

    ORDER = "commande"
    ALL = "tout"


def pending_shipment(session: Session, order: ProductionOrder) -> Shipment | None:
    return next((s for s in _shipments(session, order) if s.status is ShipmentStatus.PENDING), None)


def validate_shipment(
    session: Session,
    order: ProductionOrder,
    *,
    actor: str,
    batch_id: str | None = None,
    choice: ShipmentChoice | None = None,
) -> Shipment | None:
    """La propriétaire valide l'envoi de toutes les pièces prêtes. Un envoi en attente
    doit d'abord être rejoué : un seul envoi en attente par ordre. Avec un surplus, elle
    choisit ; « commande seule » garde le surplus, et s'il ne reste rien à envoyer, aucun
    envoi n'est créé (None) et l'ordre peut se terminer."""
    if order.status not in PRODUCING:
        raise ShipmentRefusedError("shipment.error.order_status")
    if pending_shipment(session, order) is not None:
        raise ShipmentRefusedError("shipment.error.pending")
    ready = ready_to_ship(session, order)
    if not ready:
        raise ShipmentRefusedError("shipment.error.nothing_ready")
    extra = surplus(session, order)
    if extra and choice is None:
        raise ShipmentRefusedError("shipment.error.choose")
    if extra and choice is ShipmentChoice.ORDER:
        session.add_all(
            KeptPiece(order_id=order.id, variant_id=v, quantity=q) for v, q in extra.items()
        )
        record_event(
            session,
            kind="order.surplus_kept",
            entity="order",
            entity_id=order.id,
            actor=actor,
            payload={"kept": {str(v): q for v, q in extra.items()}},
        )
        session.flush()
        ready = {v: q - extra.get(v, 0) for v, q in ready.items() if q > extra.get(v, 0)}
        if not ready:
            update_order_after_shipment(session, order, actor=actor)
            return None
    shipment = create_shipment(session, order, ready, actor=actor, batch_id=batch_id)
    record_event(
        session,
        kind="shipment.validated",
        entity="shipment",
        entity_id=shipment.id,
        actor=actor,
        payload={"batch_id": shipment.batch_id, "lines": {str(v): q for v, q in ready.items()}},
    )
    session.flush()
    return shipment


def complete_order_if_all_sent(session: Session, order: ProductionOrder, *, actor: str) -> bool:
    """Ordre terminé : lots finis, pièces bonnes envoyées, aucune retouche en attente."""
    if order.status not in PRODUCING:
        return False
    batches = _batches(session, order)
    if not batches or any(card.status is not CardStatus.DONE for card in batches):
        return False
    shipments = _shipments(session, order)
    if any(s.status is ShipmentStatus.PENDING for s in shipments):
        return False
    if any(total.rework for total in defect_totals(session, order).values()):
        return False
    sent = _shipped(shipments, sent_only=True) + _kept(session, order)
    if sent != Counter(good_pieces(session, order)):
        return False
    transition_order(session, order, OrderStatus.DONE, actor=actor)
    return True


def update_order_after_shipment(session: Session, order: ProductionOrder, *, actor: str) -> None:
    """Après un envoi : ordre terminé, ou « partiellement livré » s'il reste des pièces."""
    if complete_order_if_all_sent(session, order, actor=actor):
        return
    if order.status is OrderStatus.IN_PRODUCTION and any(
        s.status is ShipmentStatus.SENT for s in _shipments(session, order)
    ):
        transition_order(session, order, OrderStatus.PARTIALLY_DELIVERED, actor=actor)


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


def send_and_update(
    session: Session, shop: ShopGateway, shipment: Shipment, *, actor: str
) -> tuple[str, dict[str, object]] | None:
    """Envoie (ou rejoue) puis met l'ordre à jour. En cas d'échec, l'envoi reste en attente :
    renvoie la clé du message et ses paramètres. L'appelant enregistre dans les deux cas."""
    try:
        send_shipment(session, shop, shipment, actor=actor)
    except ShopRateLimitedError as exc:
        if exc.retry_after is not None:
            return "shipment.error.rate_limited", {"seconds": exc.retry_after}
        return "shipment.error.unavailable", {}
    except ShopUnavailableError:
        return "shipment.error.unavailable", {}
    except ShopSkuNotFoundError as exc:
        return "shipment.error.unknown_sku", {"skus": ", ".join(exc.args)}
    except StockEntryConflictError:
        return "shipment.error.conflict", {}
    update_order_after_shipment(session, shipment.order, actor=actor)
    return None
