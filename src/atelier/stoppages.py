"""Vue d'ensemble de ce qui est arrêté (tâche 4.3, ADR 0024 et 0026), pour la propriétaire.

Deux origines : un blocage qu'elle a déclaré, ou une opération qu'aucune ouvrière présente ne
sait faire. Dans ce second cas, la cause est « absence » si une ouvrière de l'atelier connaît
l'opération, « compétence » sinon. Le travail est montré, jamais qui est absente : `Stoppage`
ne porte ni code ni prénom. Une carte n'est comptée que sous une cause.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.blockages import open_blockages
from atelier.models import Card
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

    blockages = open_blockages(session)
    blocked_cards = {b.card_id for b in blockages if b.card_id is not None}
    rows = []
    for b in blockages:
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
