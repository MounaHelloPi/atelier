"""Blocages (tâche 4.3, ADR 0026) : ce qui empêche une opération ou une carte d'avancer.

Seule la propriétaire déclare et lève un blocage. L'agent le voit sur la carte (`blocked`) et
le vérificateur l'impose : sans blocage déclaré, l'agent ne peut pas retenir un lot.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Query, Session

from atelier.events import record_event
from atelier.machines import stopped_operations
from atelier.models import (
    CLOSED_ORDERS,
    Blockage,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Operation,
    ProductionOrder,
)


class BlockageError(ValueError):
    """Déclaration impossible ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def open_blockages(session: Session) -> list[Blockage]:
    return session.query(Blockage).filter_by(closed_at=None).order_by(Blockage.id).all()


def open_cards(session: Session) -> Query[Card]:
    """Cartes qu'un blocage peut viser : pas finies, et leur ordre non plus."""
    return (
        session.query(Card)
        .join(ProductionOrder, Card.order_id == ProductionOrder.id)
        .filter(Card.status != CardStatus.DONE, ProductionOrder.status.not_in(CLOSED_ORDERS))
    )


@dataclass(frozen=True)
class Stops:
    """Ce qui est arrêté : blocages déclarés, et opérations sans machine en marche."""

    declared: list[Blockage]
    machines: frozenset[int | None]  # opérations ; `None` est la coupe


def current_stops(session: Session) -> Stops:
    return Stops(open_blockages(session), stopped_operations(session))


def cause_of(stops: Stops, card: Card) -> BlockageCause | None:
    """Cause qui bloque cette carte : sa commande suspendue, puis la sienne, puis celle de son
    opération."""
    if card.order.suspended_at is not None:
        return BlockageCause.SUSPENDED
    own = next((b.cause for b in stops.declared if b.card_id == card.id), None)
    if own is not None:
        return own
    if card.operation_id is None and card.kind is not CardKind.CUTTING:
        return None
    broken = BlockageCause.MACHINE if card.operation_id in stops.machines else None
    declared = (
        b.cause for b in stops.declared if b.card_id is None and b.operation_id == card.operation_id
    )
    return next(declared, broken)


def open_blockage(
    session: Session,
    cause: BlockageCause,
    *,
    at: datetime,
    actor: str,
    operation_id: int | None = None,
    card_id: int | None = None,
) -> Blockage:
    if (operation_id is None) == (card_id is None):
        raise BlockageError("blockage.error.target")
    if cause is BlockageCause.SUSPENDED:
        raise BlockageError("blockage.error.cause")
    if operation_id is not None and session.get(Operation, operation_id) is None:
        raise BlockageError("blockage.error.target")
    if card_id is not None and open_cards(session).filter(Card.id == card_id).first() is None:
        raise BlockageError("blockage.error.target")
    if any(
        b.operation_id == operation_id and b.card_id == card_id for b in open_blockages(session)
    ):
        raise BlockageError("blockage.error.already")
    blockage = Blockage(cause=cause, operation_id=operation_id, card_id=card_id, opened_at=at)
    session.add(blockage)
    session.flush()
    record_event(
        session,
        kind="blockage.opened",
        entity="blockage",
        entity_id=blockage.id,
        actor=actor,
        payload={"cause": cause.value, "operation_id": operation_id, "card_id": card_id},
    )
    return blockage


def close_blockage(session: Session, blockage: Blockage, *, at: datetime, actor: str) -> None:
    if blockage.closed_at is not None:
        return
    blockage.closed_at = at
    session.flush()
    record_event(
        session, kind="blockage.closed", entity="blockage", entity_id=blockage.id, actor=actor
    )
