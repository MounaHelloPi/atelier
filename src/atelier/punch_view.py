"""Ce que le poste de pointage montre à une ouvrière reconnue (tâche 3.8, ADR 0027).

Lecture seule : l'écran propose, `punching.punch` vérifie et enregistre comme avant.
Ni retard, ni durée, ni chiffre sur la personne : seulement son lot et ce qu'elle peut faire.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.board import next_card
from atelier.models import Card, CardKind, Worker
from atelier.punching import current_card, exit_in_progress, is_present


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


def _card(card: Card) -> PunchCard:
    return PunchCard(
        id=card.id,
        article=card.order.article.name,
        operation=card.operation.name if card.operation else None,
        batch_number=card.batch_number,
        rework=card.kind is CardKind.REWORK,
        quantity=card.quantity,
    )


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
        return PunchView(name, True, _card(following), False, actions, True)
    return PunchView(name, True, None, False, ("exit", "departure"), True)
