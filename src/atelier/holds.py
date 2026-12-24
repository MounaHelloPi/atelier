"""Commandes en attente (tâche 8.9, ADR 0026) : déclarer et lever un blocage depuis « À faire ».

Une panne se note à l'écran Machines et une absence à l'écran Ouvrières ; ici, ce qui manque à une
commande : la matière, une consigne claire, ou autre chose.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, close_blockage, open_blockage, open_blockages
from atelier.lots import Lot, OrderWork, orders_with_lots
from atelier.models import Blockage, BlockageCause, Card

HOLD_CAUSES = (BlockageCause.MATERIAL, BlockageCause.INSTRUCTION, BlockageCause.OTHER)


@dataclass(frozen=True)
class Hold:
    causes: tuple[str, ...]  # causes déclarées sur des lots de la commande
    free: tuple[Lot, ...]  # lots qui peuvent encore être mis en attente


def _of_order(session: Session, order_id: int) -> list[Blockage]:
    return [
        b
        for b in open_blockages(session)
        if b.card_id is not None and session.get_one(Card, b.card_id).order_id == order_id
    ]


def build_holds(session: Session, orders: Sequence[OrderWork]) -> dict[int, Hold]:
    held = {b.card_id: b.cause.value for b in open_blockages(session) if b.card_id is not None}
    return {
        o.id: Hold(
            causes=tuple(dict.fromkeys(held[x.card_id] for x in o.lots if x.card_id in held)),
            free=o.keep(lambda lot: lot.card_id not in held).lots,
        )
        for o in orders
    }


def hold_lots(
    session: Session, order_id: int, lots: Sequence[str], cause: str, *, at: datetime, actor: str
) -> None:
    """`lots` : cartes du moment des lots choisis. Une seule refusée refuse tout."""
    if cause not in {c.value for c in HOLD_CAUSES}:
        raise BlockageError("blockage.error.cause")
    order = next((o for o in orders_with_lots(session) if o.id == order_id), None)
    known = {str(lot.card_id) for lot in order.lots if lot.card_id is not None} if order else set()
    if not lots or not known.issuperset(lots):
        raise BlockageError("hold.error.lot")
    for card_id in dict.fromkeys(lots):
        open_blockage(session, BlockageCause(cause), at=at, actor=actor, card_id=int(card_id))


def release_order(session: Session, order_id: int, cause: str, *, at: datetime, actor: str) -> bool:
    """Lève les blocages de cette cause sur les lots de la commande. Faux : il n'y en a pas."""
    found = [b for b in _of_order(session, order_id) if b.cause.value == cause]
    for blockage in found:
        close_blockage(session, blockage, at=at, actor=actor)
    return bool(found)
