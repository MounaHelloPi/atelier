"""Ce que le poste de pointage montre à une ouvrière reconnue (tâche 3.8, ADR 0027).

Lecture seule : l'écran propose, `punching.punch` vérifie et enregistre comme avant.
Ni retard, ni durée, ni chiffre sur la personne : seulement son lot et ce qu'elle peut faire.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.board import next_card
from atelier.lots import orders_with_lots
from atelier.models import Card, CardKind, Skill, Worker
from atelier.punching import can_start, current_card, exit_in_progress, is_present


@dataclass(frozen=True)
class PunchCard:
    id: int
    article: str
    operation: str | None  # None pour une carte de coupe
    batch_number: int | None
    rework: bool
    quantity: int


@dataclass(frozen=True)
class PunchView:
    first_name: str
    present: bool
    card: PunchCard | None
    running: bool  # la carte est en cours ; sinon c'est la prochaine
    actions: tuple[str, ...]  # la première est l'action principale
    can_choose: bool  # commencer un autre lot que celui proposé
    others: tuple[PunchCard, ...] = ()  # ces autres lots, sans numéro à taper


def _card(card: Card) -> PunchCard:
    return PunchCard(
        id=card.id,
        article=card.order.article.name,
        operation=card.operation.name if card.operation else None,
        batch_number=card.batch_number,
        rework=card.kind is CardKind.REWORK,
        quantity=card.quantity,
    )


def _other_cards(
    session: Session, worker: Worker, at: datetime, proposed: Card | None
) -> tuple[PunchCard, ...]:
    """Le travail du moment de chaque lot, qu'elle peut commencer ou reprendre : d'abord ce
    qu'elle sait faire, et tout si aucun savoir-faire n'est noté. Un lot bloqué n'y est pas."""
    known = {s.operation_id for s in session.query(Skill).filter_by(worker_id=worker.id)}
    cards = [
        card
        for order in orders_with_lots(session)
        for lot in order.lots
        if lot.card_id is not None
        and lot.cause is None
        and (proposed is None or lot.card_id != proposed.id)
        and can_start(session, card := session.get_one(Card, lot.card_id), worker, at)
    ]
    able = [
        c for c in cards if (worker.can_cut if c.operation_id is None else c.operation_id in known)
    ]
    return tuple(_card(c) for c in (able if known or worker.can_cut else cards))


def build_punch_view(session: Session, worker: Worker, at: datetime) -> PunchView:
    name = worker.first_name
    if not is_present(session, worker, at):
        return PunchView(name, False, None, False, ("arrival",), False)
    if exit_in_progress(session, worker, at) is not None:
        return PunchView(name, True, None, False, ("return", "departure"), False)
    running = current_card(session, worker)
    if running is not None:
        return PunchView(name, True, _card(running), True, ("card_end", "exit", "departure"), False)
    following = next_card(session, worker, at)
    if following is not None:
        actions = ("card_start", "exit", "departure")
        others = _other_cards(session, worker, at, following)
        return PunchView(name, True, _card(following), False, actions, True, others)
    others = _other_cards(session, worker, at, None)
    return PunchView(name, True, None, False, ("exit", "departure"), True, others)
