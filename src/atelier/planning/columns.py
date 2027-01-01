"""Plan en colonnes (tâches 3.9 et 8.5, ADR 0027 et 0042) : une colonne par ouvrière, ses cartes
dans l'ordre, et une colonne « Sans ouvrière ».

Temps estimé de chaque lot et total prévu par ouvrière, pour la propriétaire seule (ADR 0061) ;
jamais un temps réel par ouvrière (ADR 0024) : les champs ci-dessous sont la liste blanche de ce
qui s'affiche. Les ouvrières proposées pour une carte évitent les refus évidents
(absente, sans la compétence, sans machine libre) ; c'est toujours le vérificateur qui tranche.
"""

from dataclasses import dataclass, field

from atelier.models import Card, CardKind, CardStatus, Plan
from atelier.planning.moves import Board
from atelier.planning.planner import WORKDAY_MINUTES, card_minutes
from atelier.planning.schemas import CardView, PlannedCard, Snapshot
from atelier.planning.service import plan_as_proposal
from atelier.planning.stations import share


@dataclass(frozen=True)
class PlanCard:
    id: int
    article: str
    order: int
    operation: str | None  # None : coupe
    batch: int | None
    rework: bool
    sku: str
    quantity: int
    minutes: int | None  # temps estimé qui reste, le même pour toutes ; None : lot fini
    urgent: bool
    in_progress: bool
    started: bool = False  # commencé : `minutes` est ce qui reste (ADR 0070)
    done: bool = False  # lot terminé depuis la validation du plan
    moved_from: str | None = None  # ouvrière dans le plan suivi, si elle change
    is_new: bool = False  # absente du plan suivi
    reason: str | None = None  # pourquoi elle est sans ouvrière
    can: list[str] = field(default_factory=list)  # codes de celles à qui on peut la donner
    then: list[str] = field(default_factory=list)  # suite du lot, sans ouvrière elle aussi


@dataclass(frozen=True)
class Column:
    code: str
    worker: str
    cards: list[PlanCard]
    reordered: bool  # mêmes cartes, autre ordre que dans le plan suivi
    idle: bool = False  # présente, sans lot en cours ni lot suivant (ADR 0056)
    machines: list[str] = field(default_factory=list)  # les siennes dans ce plan (ADR 0060)
    minutes: int = 0  # total estimé de ce qui lui reste (ADR 0061 et 0070)

    @property
    def over_a_day(self) -> bool:
        return self.minutes > WORKDAY_MINUTES


@dataclass(frozen=True)
class MachineChoice:
    """Une machine du plan proposé, et celles à qui la donner pour aujourd'hui."""

    id: int
    name: str
    user: str | None
    can: list[str]


@dataclass(frozen=True)
class PlanColumns:
    columns: list[Column]
    unassigned: list[PlanCard]
    not_chosen: list[PlanCard]  # pas choisies pour aujourd'hui : repliées
    has_changes: bool
    machines: list[MachineChoice] = field(default_factory=list)  # plan proposé seulement

    @property
    def cards(self) -> list[PlanCard]:
        placed = [card for column in self.columns for card in column.cards]
        return [*self.unassigned, *self.not_chosen, *placed]


def _queues(plan: Plan | None) -> dict[str, list[int]]:
    queues: dict[str, list[int]] = {}
    for a in sorted(plan.assignments, key=lambda a: a.position) if plan else []:
        queues.setdefault(a.worker.code, []).append(a.card_id)
    return queues


def _step(card: Card) -> int:
    return next((s.position for s in card.order.steps if s.operation_id == card.operation_id), 0)


def build_columns(
    plan: Plan,
    cards: dict[int, Card],
    workers: dict[str, str],
    snapshot: Snapshot,
    *,
    followed: Plan | None = None,
    editable: bool = False,
    idle: frozenset[str] = frozenset(),
    names: dict[int, str] | None = None,
) -> PlanColumns:
    """`followed` : plan suivi, pour montrer ce qui change. `editable` : plan proposé, dont les
    cartes se donnent ; chaque ouvrière présente a alors sa colonne, même vide. `idle` : celles qui
    n'ont pas de tâche dans le plan suivi ; elles y ont aussi leur colonne. `names` : nom de chaque
    machine, pour un plan proposé."""
    queues, before = _queues(plan), _queues(followed)
    holder_before = {card_id: code for code, queue in before.items() for card_id in queue}
    views = {c.id: c for c in snapshot.cards}
    present = [w for w in snapshot.workers if w.present]
    here = {w.code for w in present}
    uses = plan_as_proposal(plan).machines
    given = [
        PlannedCard(card_id=c, worker_code=code, position=i)
        for code, queue in queues.items()
        for i, c in enumerate(queue)
    ]

    def can(view: CardView | None) -> list[str]:
        if not editable or view is None or view.status == "in_progress" or view.blocked:
            return []
        if view.status == "paused" and view.held_by in here:
            return []  # elle reste à celle qui l'a commencée (ADR 0019)
        # Sans cette carte : celle qui n'a qu'elle sur sa machine la laisse en la donnant.
        stations = share(snapshot, [a for a in given if a.card_id != view.id], uses)
        return [w.code for w in present if stations.can_take(w, view)]

    def show(
        card_id: int, code: str | None, reason: str | None = None, then: list[int] | None = None
    ) -> PlanCard:
        card, old = cards[card_id], holder_before.get(card_id)
        return PlanCard(
            id=card.id,
            article=card.order.article.name,
            order=card.order_id,
            operation=card.operation.name if card.operation else None,
            batch=card.batch_number,
            rework=card.kind is CardKind.REWORK,
            sku=card.variant.sku if card.variant else "",
            quantity=card.quantity,
            minutes=card_minutes(views[card_id]) if card_id in views else None,
            urgent=card.order.urgent,
            in_progress=card.status is CardStatus.IN_PROGRESS,
            started=card_id in views and views[card_id].worked_minutes > 0,
            done=card.status is CardStatus.DONE,
            moved_from=workers[old] if old is not None and old != code else None,
            is_new=followed is not None and old is None and code is not None,
            reason=reason,
            can=can(views.get(card_id)),
            then=[op.name for i in then or [] if (op := cards[i].operation) is not None],
        )

    columns = []
    for code in sorted(queues.keys() | (here if editable else idle)):
        queue = queues.get(code, [])
        kept = [c for c in queue if holder_before.get(c) == code]
        columns.append(
            Column(
                code=code,
                worker=workers[code],
                cards=[show(card_id, code) for card_id in queue],
                idle=code in idle,
                minutes=sum(card_minutes(views[c]) for c in queue if c in views),
                machines=[u.machine.name for u in plan.machines if u.worker.code == code],
                reordered=kept != [c for c in before.get(code, []) if c in kept],
            )
        )
    # Un lot sans ouvrière : une seule carte, sa première étape, puis le nom des suivantes.
    reasons = {u["card_id"]: u["reason"] for u in plan.unassigned}
    lots: dict[tuple[object, ...], list[int]] = {}
    for card_id in reasons:
        card = cards[card_id]
        alone = card.id if card.kind is not CardKind.BATCH else 0
        key = (card.order_id, card.variant_id, card.batch_number, alone)
        lots.setdefault(key, []).append(card_id)
    unassigned, not_chosen = [], []
    for ids in lots.values():
        first, *rest = sorted(ids, key=lambda i: _step(cards[i]))
        shown = show(first, None, reasons[first], rest)
        view = views.get(first)
        aside = view is not None and snapshot.set_aside(view) and not view.blocked
        (not_chosen if aside else unassigned).append(shown)
    placed = [c for column in columns for c in column.cards]
    changed = any(c.moved_from or c.is_new for c in [*placed, *unassigned, *not_chosen])
    changed = changed or any(c.reordered for c in columns)
    choices = _machine_choices(plan, snapshot, names or {}) if editable else []
    return PlanColumns(columns, unassigned, not_chosen, changed, choices)


def _machine_choices(plan: Plan, snapshot: Snapshot, names: dict[int, str]) -> list[MachineChoice]:
    """Les machines qu'on peut faire changer de main ; une seule réponse possible : pas de choix."""
    found, proposal = [], plan_as_proposal(plan)
    now = Board(snapshot, proposal).stations()
    for machine in snapshot.machines:
        user = now.holder(machine.id)
        can = [
            w.code
            for w in snapshot.workers
            if w.code != user and Board(snapshot, proposal).use_machine(machine.id, w.code)
        ]
        if can:
            found.append(MachineChoice(machine.id, names[machine.id], user, can))
    return found
