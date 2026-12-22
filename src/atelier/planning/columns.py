"""Plan en colonnes (tâche 3.9, ADR 0027) : une colonne par ouvrière, ses cartes dans l'ordre.

Ni total, ni durée, ni charge par ouvrière (ADR 0024) : les champs ci-dessous sont la liste
blanche de ce qui s'affiche. Les places proposées évitent les refus évidents (absente, sans la
compétence) ; c'est toujours le vérificateur qui tranche quand la propriétaire change une carte.
"""

from dataclasses import dataclass, field

from atelier.models import Card, CardKind, CardStatus, Plan, Worker
from atelier.planning.schemas import CardView, Snapshot
from atelier.planning.verifier import competent


@dataclass(frozen=True)
class Place:
    value: str  # « code:rang », relu par `parse_place`
    after: int | None  # carte qui précède ; None : en premier


@dataclass(frozen=True)
class PlaceGroup:
    worker: str
    places: list[Place]


@dataclass(frozen=True)
class PlanCard:
    id: int
    article: str
    operation: str | None  # None : coupe
    batch: int | None
    rework: bool
    sku: str
    quantity: int
    urgent: bool
    in_progress: bool
    done: bool = False  # lot terminé depuis la validation du plan
    moved_from: str | None = None  # ouvrière dans le plan suivi, si elle change
    is_new: bool = False  # absente du plan suivi
    reason: str | None = None  # pourquoi elle est sans ouvrière
    places: list[PlaceGroup] = field(default_factory=list)


@dataclass(frozen=True)
class Column:
    worker: str
    cards: list[PlanCard]
    reordered: bool  # mêmes cartes, autre ordre que dans le plan suivi


@dataclass(frozen=True)
class PlanColumns:
    columns: list[Column]
    unassigned: list[PlanCard]
    has_changes: bool


def label(worker: Worker) -> str:
    return f"{worker.first_name} ({worker.code})"


def parse_place(value: str) -> tuple[str, int]:
    """`ValueError` si le texte n'est pas « code:rang »."""
    code, _, rank = value.rpartition(":")
    position = int(rank)
    if not code or position < 0:
        raise ValueError(value)
    return code, position


def _queues(plan: Plan | None) -> dict[str, list[int]]:
    queues: dict[str, list[int]] = {}
    for a in sorted(plan.assignments, key=lambda a: a.position) if plan else []:
        queues.setdefault(a.worker.code, []).append(a.card_id)
    return queues


def build_columns(
    plan: Plan,
    cards: dict[int, Card],
    workers: dict[str, Worker],
    *,
    followed: Plan | None = None,
    snapshot: Snapshot | None = None,
) -> PlanColumns:
    """`followed` : plan suivi, pour montrer ce qui change. `snapshot` : état de l'atelier, pour
    proposer d'autres places ; sans lui, les cartes sont en lecture seule."""
    queues, before = _queues(plan), _queues(followed)
    holder_before = {card_id: code for code, queue in before.items() for card_id in queue}
    views = {c.id: c for c in snapshot.cards} if snapshot else {}

    def places(view: CardView | None, code: str | None) -> list[PlaceGroup]:
        if snapshot is None or view is None or view.status == "in_progress" or view.blocked:
            return []
        groups = []
        for w in snapshot.workers:
            if not w.present or not competent(w, view):
                continue
            queue = queues.get(w.code, [])
            here = queue.index(view.id) if w.code == code else None
            # Rien ne passe avant une carte en cours : la place serait toujours refusée.
            first = 1 if w.current_card_id in queue else 0
            others = [None, *(card_id for card_id in queue if card_id != view.id)]
            options = [
                Place(value=f"{w.code}:{rank}", after=after)
                for rank, after in enumerate(others)
                if rank != here and rank >= first
            ]
            if options:
                groups.append(PlaceGroup(worker=label(workers[w.code]), places=options))
        return groups

    def view(card_id: int, code: str | None, reason: str | None = None) -> PlanCard:
        card, old = cards[card_id], holder_before.get(card_id)
        return PlanCard(
            id=card.id,
            article=card.order.article.name,
            operation=card.operation.name if card.operation else None,
            batch=card.batch_number,
            rework=card.kind is CardKind.REWORK,
            sku=card.variant.sku if card.variant else "",
            quantity=card.quantity,
            urgent=card.order.urgent,
            in_progress=card.status is CardStatus.IN_PROGRESS,
            done=card.status is CardStatus.DONE,
            moved_from=label(workers[old]) if old is not None and old != code else None,
            is_new=followed is not None and old is None and code is not None,
            reason=reason,
            places=places(views.get(card_id), code),
        )

    columns = []
    for code in sorted(queues):
        kept = [c for c in queues[code] if holder_before.get(c) == code]
        columns.append(
            Column(
                worker=label(workers[code]),
                cards=[view(card_id, code) for card_id in queues[code]],
                reordered=kept != [c for c in before.get(code, []) if c in kept],
            )
        )
    unassigned = [view(u["card_id"], None, u["reason"]) for u in plan.unassigned]
    shown = [*unassigned, *(c for column in columns for c in column.cards)]
    changed = any(c.moved_from or c.is_new for c in shown) or any(c.reordered for c in columns)
    return PlanColumns(columns=columns, unassigned=unassigned, has_changes=changed)
