"""Grand écran (tâche 1.7) : pour chaque ouvrière présente, prénom, lot en cours, lot suivant.

Écran affiché dans l'atelier, vu par toutes : il ne porte que ce qui sert à travailler.
Jamais de motif, de retard, de note, d'échéance, d'alerte ni de code d'ouvrière (le code
sert à pointer). Les champs de `BoardRow` et `BoardCard` sont la liste blanche de ce qui
peut s'afficher ; un test casse si un champ y est ajouté.

Lot en cours : celui que l'ouvrière a pointé et pas encore fini. Lot suivant : sa première
carte du plan validé (par rang) encore à faire, ou en pause et qu'elle peut reprendre :
commencée par elle, ou d'une titulaire absente (tâche 2.1). Une carte bloquée est sautée,
sans que la cause soit affichée (ADR 0026).
Sans plan validé, pas de lot suivant : un plan proposé n'est jamais montré aux ouvrières.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.blockages import cause_of, open_blockages
from atelier.models import Assignment, Card, CardStatus, Worker
from atelier.planning.service import current_plan
from atelier.punching import can_resume, current_card, is_present


@dataclass(frozen=True)
class BoardCard:
    card_id: int
    operation: str | None  # nom de l'opération ; None pour une carte de coupe
    sku: str
    quantity: int


@dataclass(frozen=True)
class BoardRow:
    first_name: str
    current: BoardCard | None
    next: BoardCard | None


def _view(card: Card) -> BoardCard:
    return BoardCard(
        card_id=card.id,
        operation=card.operation.name if card.operation else None,
        sku=card.variant.sku if card.variant else "",
        quantity=card.quantity,
    )


def _is_next_for(session: Session, card: Card, worker: Worker, at: datetime) -> bool:
    if card.status is CardStatus.TODO:
        return True
    return card.status is CardStatus.PAUSED and can_resume(session, card, worker, at)


def build_board(session: Session, at: datetime) -> list[BoardRow]:
    """Lecture seule ; ouvrières présentes le jour de l'atelier de `at`, triées par prénom."""
    plan = current_plan(session)
    blockages = open_blockages(session)
    queues: dict[int, list[Assignment]] = {}
    if plan is not None:
        for a in sorted(plan.assignments, key=lambda a: (a.position, a.id)):
            queues.setdefault(a.worker_id, []).append(a)
    rows = []
    workers = session.query(Worker).filter_by(active=True).order_by(Worker.first_name, Worker.id)
    for worker in workers:
        if not is_present(session, worker, at):
            continue
        running = current_card(session, worker)
        following = next(
            (
                a.card
                for a in queues.get(worker.id, [])
                if (running is None or a.card_id != running.id)
                and cause_of(blockages, a.card) is None
                and _is_next_for(session, a.card, worker, at)
            ),
            None,
        )
        rows.append(
            BoardRow(
                first_name=worker.first_name,
                current=_view(running) if running else None,
                next=_view(following) if following else None,
            )
        )
    return rows
