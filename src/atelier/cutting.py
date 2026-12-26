"""Coupe et lots (tâche 1.5, ADR 0016).

Au lancement, une carte de coupe par variante. À la fin de la coupe (pointée), la
propriétaire saisit la quantité réellement coupée ; le code propose des lots de la
taille par défaut (réglable), qu'elle peut ajuster. Les mêmes lots sont créés sur
chaque opération de l'ordre, avec le même numéro : total des lots par étape = quantité
coupée. Les lots d'une variante peuvent être refaits tant qu'aucun n'a commencé.
"""

from collections.abc import Collection

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import (
    CLOSED_ORDERS,
    Assignment,
    Card,
    CardKind,
    CardStatus,
    OrderStatus,
    ProductionOrder,
)
from atelier.states import transition_order

# Au-delà, une faute de frappe : l'aperçu des lots en dessinerait trop.
MAX_CUT = 10_000


class CuttingRefusedError(ValueError):
    """Saisie de coupe refusée ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def propose_batch_sizes(total: int, batch_size: int) -> list[int]:
    """Lots pleins de `batch_size`, plus un dernier lot pour le reste."""
    if batch_size < 1 or total < 0:
        raise ValueError("invalid batch proposal")
    full, rest = divmod(total, batch_size)
    return [batch_size] * full + ([rest] if rest else [])


def create_cutting_cards(
    session: Session, order: ProductionOrder, *, actor: str, variant_ids: Collection[int] = ()
) -> list[Card]:
    """Une carte par variante ; `variant_ids` : seulement celles ajoutées par une correction."""
    cards = [
        Card(
            order_id=order.id,
            kind=CardKind.CUTTING,
            variant_id=line.variant_id,
            quantity=line.quantity,
        )
        for line in order.lines
        if not variant_ids or line.variant_id in variant_ids
    ]
    session.add_all(cards)
    session.flush()
    for card in cards:
        record_event(
            session,
            kind="card.created",
            entity="card",
            entity_id=card.id,
            actor=actor,
            payload={"kind": CardKind.CUTTING.value, "quantity": card.quantity},
        )
    return cards


def cutting_cards(session: Session, order: ProductionOrder) -> list[Card]:
    """Sans les coupes retirées par une correction : leur quantité est zéro (ADR 0067)."""
    return (
        session.query(Card)
        .filter(Card.order_id == order.id, Card.kind == CardKind.CUTTING, Card.quantity > 0)
        .order_by(Card.id)
        .all()
    )


def batch_cards(session: Session, order: ProductionOrder, variant_id: int | None) -> list[Card]:
    return (
        session.query(Card)
        .filter_by(order_id=order.id, kind=CardKind.BATCH, variant_id=variant_id)
        .order_by(Card.batch_number, Card.operation_id)
        .all()
    )


def on_card_started(session: Session, card: Card, *, actor: str) -> None:
    """Première coupe commencée : l'ordre passe « en coupe »."""
    if card.kind is CardKind.CUTTING and card.order.status is OrderStatus.LAUNCHED:
        transition_order(session, card.order, OrderStatus.CUTTING, actor=actor)


def record_cut(
    session: Session,
    card: Card,
    cut_quantity: int,
    *,
    batch_sizes: list[int] | None = None,
    default_batch_size: int,
    actor: str,
) -> list[Card]:
    """Enregistre la quantité coupée et (re)crée les lots de la variante sur chaque opération."""
    if card.kind is not CardKind.CUTTING or card.quantity == 0:
        raise CuttingRefusedError("cut.error.not_a_cut")
    if card.order.status in CLOSED_ORDERS:
        raise CuttingRefusedError("cut.error.order_closed")
    if card.status is not CardStatus.DONE:
        raise CuttingRefusedError("cut.error.not_finished")
    # Coupe à 0 refusée en attendant la règle de la propriétaire : l'ordre passerait
    # « en production » sans aucun lot et ne pourrait jamais être terminé.
    if cut_quantity < 1:
        raise CuttingRefusedError("cut.error.quantity")
    if batch_sizes is None:
        batch_sizes = propose_batch_sizes(cut_quantity, default_batch_size)
    if any(size < 1 for size in batch_sizes) or sum(batch_sizes) != cut_quantity:
        raise CuttingRefusedError("cut.error.batch_sizes")

    order = card.order
    existing = batch_cards(session, order, card.variant_id)
    if any(b.status is not CardStatus.TODO for b in existing):
        raise CuttingRefusedError("cut.error.batches_started")
    old_ids = [b.id for b in existing]
    if old_ids and session.query(Assignment).filter(Assignment.card_id.in_(old_ids)).first():
        raise CuttingRefusedError("cut.error.batches_planned")
    for old in existing:
        session.delete(old)
    session.flush()

    card.cut_quantity = cut_quantity
    created = [
        Card(
            order_id=order.id,
            kind=CardKind.BATCH,
            operation_id=step.operation_id,
            variant_id=card.variant_id,
            quantity=size,
            batch_number=number,
        )
        for number, size in enumerate(batch_sizes, start=1)
        for step in order.steps
    ]
    session.add_all(created)
    session.flush()
    for old_id in old_ids:
        record_event(session, kind="card.deleted", entity="card", entity_id=old_id, actor=actor)
    for batch in created:
        record_event(
            session,
            kind="card.created",
            entity="card",
            entity_id=batch.id,
            actor=actor,
            payload={
                "kind": CardKind.BATCH.value,
                "operation_id": batch.operation_id,
                "variant_id": batch.variant_id,
                "batch_number": batch.batch_number,
                "quantity": batch.quantity,
            },
        )
    record_event(
        session,
        kind="cut.recorded",
        entity="card",
        entity_id=card.id,
        actor=actor,
        payload={
            "cut_quantity": cut_quantity,
            "batch_sizes": list(batch_sizes),
            "replaced_card_ids": old_ids,
            "created_card_ids": [b.id for b in created],
        },
    )

    finish_cutting(session, order, actor=actor)
    return created


def finish_cutting(session: Session, order: ProductionOrder, *, actor: str) -> None:
    """Toutes les coupes sont notées : l'ordre passe « en fabrication »."""
    if order.status is OrderStatus.CUTTING and all(
        c.cut_quantity is not None for c in cutting_cards(session, order)
    ):
        transition_order(session, order, OrderStatus.IN_PRODUCTION, actor=actor)
