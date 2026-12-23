"""Le travail choisi pour la journée (tâche 8.4, ADR 0042) : des lots, dans l'ordre voulu.

Une commande entière ajoutée d'un geste, ce sont ses lots ajoutés un par un. Le choix vaut pour un
jour. Sans choix, le plan prend tout. Une coupe choisie transmet son choix aux lots qu'elle donne :
la propriétaire n'a pas à revenir quand la coupe est finie.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.lots import Lot, LotState, OrderWork, orders_with_lots
from atelier.models import Card, CardKind, DayPick

# Un lot fini n'a plus rien à planifier ; un lot bloqué attend que son blocage soit levé.
NOT_PICKABLE = {LotState.READY, LotState.BLOCKED}


@dataclass(frozen=True)
class LotKey:
    order_id: int
    kind: CardKind
    variant_id: int | None
    number: int | None

    @property
    def text(self) -> str:
        """Écrit dans les formulaires, relu par `parse_ticket`."""
        parts = (self.order_id, self.kind.value, self.variant_id or "", self.number or "")
        return ":".join(str(part) for part in parts)


def parse_ticket(text: str) -> int | LotKey:
    """Numéro d'une commande entière, ou clé d'un lot. `ValueError` si le texte est illisible."""
    parts = text.split(":")
    if len(parts) == 1:
        return int(text)
    order_id, kind, variant_id, number = parts
    return LotKey(
        int(order_id),
        CardKind(kind),
        int(variant_id) if variant_id else None,
        int(number) if number else None,
    )


def key_of(order_id: int, lot: Lot) -> LotKey:
    return LotKey(order_id, lot.kind, lot.variant_id, lot.number)


def _rows(session: Session, day: date) -> list[DayPick]:
    return session.query(DayPick).filter_by(day=day).order_by(DayPick.position).all()


def _ranks(rows: Iterable[DayPick]) -> dict[LotKey, int]:
    return {
        LotKey(r.order_id, r.kind, r.variant_id, r.batch_number): rank
        for rank, r in enumerate(rows)
    }


def _rank(ranks: dict[LotKey, int], key: LotKey) -> int | None:
    if key in ranks:
        return ranks[key]
    if key.kind is CardKind.BATCH:
        return ranks.get(LotKey(key.order_id, CardKind.CUTTING, key.variant_id, None))
    return None


def card_ranks(session: Session, day: date) -> Callable[[Card], int | None] | None:
    """Rang de chaque carte dans le choix du jour ; `None` si rien n'a été choisi."""
    ranks = _ranks(_rows(session, day))
    if not ranks:
        return None
    return lambda c: _rank(ranks, LotKey(c.order_id, c.kind, c.variant_id, c.batch_number))


@dataclass(frozen=True)
class DayWork:
    picked: list[tuple[OrderWork, Lot]]  # dans l'ordre choisi
    waiting: list[tuple[OrderWork, list[Lot]]]  # commandes et lots pas choisis
    chosen: bool  # un choix existe, même si tout ce qui était choisi est fini


def day_work(session: Session, day: date) -> DayWork:
    ranks = _ranks(_rows(session, day))
    picked: list[tuple[int, OrderWork, Lot]] = []
    waiting = []
    for order in orders_with_lots(session):
        left = []
        for lot in order.lots:
            if lot.state is LotState.READY:
                continue
            rank = _rank(ranks, key_of(order.id, lot))
            if rank is None:
                left.append(lot)
            else:
                picked.append((rank, order, lot))
        if left:
            waiting.append((order, left))
    picked.sort(key=lambda row: row[0])
    return DayWork([(order, lot) for _, order, lot in picked], waiting, bool(ranks))


def _save(session: Session, day: date, keys: list[LotKey], *, actor: str) -> None:
    for row in _rows(session, day):
        session.delete(row)
    session.flush()
    session.add_all(
        DayPick(
            day=day,
            position=position,
            order_id=key.order_id,
            kind=key.kind,
            variant_id=key.variant_id,
            batch_number=key.number,
        )
        for position, key in enumerate(keys)
    )
    session.flush()
    record_event(
        session,
        kind="day.work_chosen",
        entity="day",
        entity_id=day.toordinal(),
        actor=actor,
        payload={"lots": [key.text for key in keys]},
    )


def _lots_of(session: Session, ticket: int | LotKey) -> list[LotKey]:
    """Les lots que désigne un ticket et qu'on peut planifier."""
    order_id = ticket if isinstance(ticket, int) else ticket.order_id
    order = next((o for o in orders_with_lots(session) if o.id == order_id), None)
    if order is None:
        return []
    keys = [key_of(order.id, lot) for lot in order.lots if lot.state not in NOT_PICKABLE]
    return keys if isinstance(ticket, int) else [key for key in keys if key == ticket]


def place(
    session: Session, day: date, ticket: int | LotKey, position: int | None = None, *, actor: str
) -> None:
    """Met un ticket dans la journée, à ce rang (à la fin sinon) ; déjà choisi, il se déplace.
    `LookupError` si le ticket ne désigne aucun lot à planifier."""
    moved = _lots_of(session, ticket)
    if not moved:
        raise LookupError(ticket)
    keys = [key_of(order.id, lot) for order, lot in day_work(session, day).picked]
    others = [key for key in keys if key not in moved]
    at = len(others) if position is None else max(0, position)
    _save(session, day, others[:at] + moved + others[at:], actor=actor)


def put_back(session: Session, day: date, ticket: int | LotKey, *, actor: str) -> None:
    """Retire un lot, ou tous ceux d'une commande, du choix du jour."""
    keys = [key_of(order.id, lot) for order, lot in day_work(session, day).picked]
    kept = [k for k in keys if (k.order_id if isinstance(ticket, int) else k) != ticket]
    if kept != keys:
        _save(session, day, kept, actor=actor)


def put_urgent_first(session: Session, day: date, order_id: int, *, actor: str) -> None:
    """Une commande devenue urgente passe devant le choix déjà fait. Sans choix, rien à faire :
    les règles la mettent déjà en tête."""
    if _rows(session, day) and _lots_of(session, order_id):
        place(session, day, order_id, 0, actor=actor)


def chosen_lots(session: Session, day: date) -> list[str]:
    """Le choix du jour tel qu'il est enregistré, à garder pour pouvoir le remettre."""
    return [key.text for key in _ranks(_rows(session, day))]


def restore_choice(session: Session, day: date, lots: list[str], *, actor: str) -> None:
    """Remet un choix relevé par `chosen_lots`."""
    keys = [key for text in lots if isinstance(key := parse_ticket(text), LotKey)]
    _save(session, day, keys, actor=actor)
