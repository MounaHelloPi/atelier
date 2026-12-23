"""Vue d'ensemble de ce qui est arrêté (tâche 4.3, ADR 0024 et 0026), pour la propriétaire.

Trois origines : un blocage qu'elle a déclaré, une opération dont toutes les machines sont en
panne, ou une opération qu'aucune ouvrière présente ne sait faire. Dans ce dernier cas, la cause est
« absence » si une ouvrière de l'atelier connaît l'opération, « compétence » sinon. Le travail est
montré, jamais qui est absente : `Stoppage` ne porte ni code ni prénom. Une carte n'est comptée
que sous une cause.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.blockages import current_stops
from atelier.lots import Lot, orders_with_lots
from atelier.machines import machines
from atelier.models import BlockageCause, Card, Operation, ProductionOrder
from atelier.planning.schemas import CardView
from atelier.planning.service import build_snapshot
from atelier.planning.verifier import competent


@dataclass(frozen=True)
class Stoppage:
    cause: str  # blockage.cause.<cause>
    operation: str | None  # nom de l'opération ; None : une carte précise, ou la coupe
    card_id: int | None  # blocage déclaré sur une seule carte
    cards: int
    orders: tuple[int, ...]
    blockage_id: int | None = None  # déclaré : la propriétaire peut le lever


@dataclass(frozen=True)
class Stoppages:
    rows: list[Stoppage]
    nobody_present: bool


def _orders(cards: list[CardView]) -> tuple[int, ...]:
    return tuple(sorted({c.order_id for c in cards}))


def build_stoppages(session: Session, at: datetime) -> Stoppages:
    """Lecture seule. Même photo et même règle de compétence que le plan."""
    # Les durées ne sont pas affichées ici : le seuil de la médiane est sans effet.
    snapshot = build_snapshot(session, at, min_batches=1)
    present = [w for w in snapshot.workers if w.present]
    running = {w.current_card_id for w in present}
    views = {c.id: c for c in snapshot.cards if c.id not in running}
    cards = session.query(Card).filter(Card.id.in_(views)).order_by(Card.id).all()

    stops = current_stops(session)
    blocked_cards = {b.card_id for b in stops.declared if b.card_id is not None}
    rows = []
    for b in stops.declared:
        held = [
            views[c.id]
            for c in cards
            if c.id == b.card_id
            or (
                b.operation_id is not None
                and c.operation_id == b.operation_id
                and c.id not in blocked_cards
            )
        ]
        rows.append(
            Stoppage(
                cause=b.cause.value,
                operation=b.operation.name if b.operation else None,
                card_id=b.card_id,
                cards=len(held),
                orders=_orders(held),
                blockage_id=b.id,
            )
        )

    # Une opération déjà déclarée bloquée n'est pas comptée une seconde fois.
    declared = {b.operation_id for b in stops.declared if b.operation_id is not None}
    for operation in sorted(stops.machines - declared, key=lambda op: op or 0):
        held = [
            views[c.id] for c in cards if c.operation_id == operation and c.id not in blocked_cards
        ]
        named = session.get(Operation, operation) if operation is not None else None
        rows.append(
            Stoppage(
                cause=BlockageCause.MACHINE.value,
                operation=named.name if named else None,
                card_id=None,
                cards=len(held),
                orders=_orders(held),
            )
        )

    waiting: dict[tuple[str, str], list[CardView]] = {}
    for card in cards:
        view = views[card.id]
        if view.blocked or any(competent(w, view) for w in present):
            continue
        known = any(competent(w, view) for w in snapshot.workers)
        if known and not present:
            continue  # personne n'est là : dit une fois pour tout l'atelier
        key = ("absence" if known else "skill", card.operation.name if card.operation else "")
        waiting.setdefault(key, []).append(view)
    rows += [
        Stoppage(
            cause=cause,
            operation=operation or None,
            card_id=None,
            cards=len(held),
            orders=_orders(held),
        )
        for (cause, operation), held in sorted(waiting.items(), key=lambda item: item[0][1])
    ]
    return Stoppages(rows=rows, nobody_present=not present)


@dataclass(frozen=True)
class Trouble:
    """Une ligne de « En ce moment ». Les lots d'une même commande arrêtés pour la même cause
    vont ensemble ; une machine en panne y figure même si une autre fait son travail."""

    cause: str
    cards: int
    orders: tuple[int, ...]
    operation: str | None = None
    article: str | None = None
    lots: tuple[Lot, ...] = ()
    blockages: tuple[int, ...] = ()
    machine: str | None = None
    machine_id: int | None = None
    stopped: bool = True  # faux : une autre machine fait ce travail


@dataclass(frozen=True)
class Troubles:
    rows: list[Trouble]
    nobody_present: bool


def build_troubles(session: Session, at: datetime) -> Troubles:
    view = build_stoppages(session, at)
    rows, by_order = [], defaultdict(list)
    broken_work: dict[str | None, Stoppage] = {}
    for s in view.rows:
        if s.card_id is not None:
            card = session.get_one(Card, s.card_id)
            by_order[(card.order_id, s.cause)].append(s)
        elif s.cause == BlockageCause.MACHINE and s.blockage_id is None:
            broken_work[s.operation] = s  # dit par la machine elle-même
        else:
            blockages = (s.blockage_id,) if s.blockage_id is not None else ()
            rows.append(Trouble(s.cause, s.cards, s.orders, s.operation, blockages=blockages))
    declared = []
    if by_order:
        lots_of = {o.id: o.lots for o in orders_with_lots(session)}
        for (order_id, cause), held in by_order.items():
            ids = {s.card_id for s in held}
            lots = tuple(lot for lot in lots_of.get(order_id, ()) if lot.card_id in ids)
            declared.append(
                Trouble(
                    cause,
                    len(held),
                    (order_id,),
                    article=session.get_one(ProductionOrder, order_id).article.name,
                    lots=lots,
                    blockages=tuple(s.blockage_id for s in held if s.blockage_id is not None),
                )
            )
    down = []
    for m in machines(session):
        if m.down_since is None:
            continue
        operation = m.operation.name if m.operation else None
        stop = broken_work.get(operation)
        down.append(
            Trouble(
                BlockageCause.MACHINE.value,
                stop.cards if stop else 0,
                stop.orders if stop else (),
                operation,
                machine=m.name,
                machine_id=m.id,
                stopped=stop is not None,
            )
        )
    return Troubles(rows=down + declared + rows, nobody_present=view.nobody_present)
