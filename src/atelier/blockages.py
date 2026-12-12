"""Blocages (tâche 4.3, ADR 0026) : ce qui empêche une opération ou une carte d'avancer.

Seule la propriétaire déclare et lève un blocage. L'agent le voit sur la carte (`blocked`) et
le vérificateur l'impose : sans blocage déclaré, l'agent ne peut pas retenir un lot.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Blockage, BlockageCause, Card, CardStatus, Operation


class BlockageError(ValueError):
    """Déclaration impossible ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def open_blockages(session: Session) -> list[Blockage]:
    return session.query(Blockage).filter_by(closed_at=None).order_by(Blockage.id).all()


def cause_of(blockages: list[Blockage], card: Card) -> BlockageCause | None:
    """Cause qui bloque cette carte : la sienne d'abord, sinon celle de son opération."""
    own = next((b.cause for b in blockages if b.card_id == card.id), None)
    if own is not None or card.operation_id is None:
        return own
    return next((b.cause for b in blockages if b.operation_id == card.operation_id), None)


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
    if operation_id is not None and session.get(Operation, operation_id) is None:
        raise BlockageError("blockage.error.target")
    if card_id is not None:
        card = session.get(Card, card_id)
        if card is None or card.status is CardStatus.DONE:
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
