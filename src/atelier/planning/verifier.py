"""Vérification d'un plan par le code (ADR 0013). Un plan avec une violation est refusé.

Vérifications : aucune absente affectée, compétence requise, ordre des opérations d'un
même lot, aucun lot oublié ni en double, lot en cours laissé à l'ouvrière qui l'a commencé
et en tête de sa file (sauf si elle est absente :
il peut alors être réaffecté), lot en pause laissé à sa titulaire présente (absente : il
attend ou est repris par une autre, ADR 0021). Une carte peut rester non affectée seulement
si aucune ouvrière présente n'a la compétence, ou si l'étape précédente du lot reste
elle-même non affectée, ou si la propriétaire l'a déclarée bloquée (ADR 0026)
ou laissée en attente (`held`, ADR 0042). Une carte
bloquée n'est jamais affectée, sauf si une ouvrière présente l'a déjà en cours. Une retouche
demande la compétence de son opération et ne suit aucune étape (ADR 0029).

Machines (ADR 0056) : une ouvrière placée ne fait que le travail de sa machine, et ce travail ne va
qu'aux ouvrières présentes qui y sont placées. Son lot en cours ou en pause lui reste.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable

from atelier.planning.schemas import CardView, PlanProposal, Snapshot, Violation, WorkerView


def competent(worker: WorkerView, card: CardView) -> bool:
    if card.kind == "cutting":
        return worker.can_cut
    return card.operation is not None and card.operation in worker.operations


class Duties:
    """Qui peut prendre quel travail : ce qu'elle sait faire, et les machines."""

    def __init__(self, workers: Iterable[WorkerView]) -> None:
        # Une ouvrière absente ne réserve rien : sinon son travail s'arrêterait pour toutes.
        self._taken = {w.machine.operation for w in workers if w.present and w.machine}

    def allowed(self, worker: WorkerView, operation: str | None) -> bool:
        """Les machines lui laissent ce travail ; `None` est la coupe."""
        if worker.machine is None:
            return operation not in self._taken
        return worker.machine.operation == operation

    def can_take(self, worker: WorkerView, card: CardView) -> bool:
        operation = None if card.kind == "cutting" else card.operation
        return competent(worker, card) and self.allowed(worker, operation)


def keeps(worker: WorkerView, card: CardView) -> bool:
    """Travail qu'elle a déjà commencé : il lui reste, quelle que soit sa machine."""
    return worker.current_card_id == card.id or (
        card.status == "paused" and card.held_by == worker.code
    )


def _previous_step(cards: dict[int, CardView], card: CardView) -> CardView | None:
    if card.kind != "batch" or not card.step:
        return None
    for other in cards.values():
        if (
            other.kind == "batch"
            and other.order_id == card.order_id
            and other.variant == card.variant
            and other.batch_number == card.batch_number
            and other.step == card.step - 1
        ):
            return other
    return None


def verify(snapshot: Snapshot, proposal: PlanProposal) -> list[Violation]:
    cards = {c.id: c for c in snapshot.cards}
    workers = {w.code: w for w in snapshot.workers}
    violations: list[Violation] = []
    duties = Duties(snapshot.workers)
    running = {w.current_card_id for w in snapshot.workers if w.present}
    held_back = {c.id for c in snapshot.cards if c.blocked and c.id not in running}

    def add(code: str, card_id: int | None = None, worker_code: str | None = None) -> None:
        v = Violation(code=code, card_id=card_id, worker_code=worker_code)  # type: ignore[arg-type]
        if v not in violations:
            violations.append(v)

    counts = Counter(a.card_id for a in proposal.assignments)
    counts.update(u.card_id for u in proposal.unassigned)
    for card_id, n in counts.items():
        if n > 1:
            add("duplicate", card_id)

    assigned = {a.card_id: a for a in proposal.assignments}
    queues: dict[str, list[int]] = defaultdict(list)
    for a in proposal.assignments:
        card, worker = cards.get(a.card_id), workers.get(a.worker_code)
        if card is None:
            add("unknown_card", a.card_id)
        if worker is None:
            add("unknown_worker", a.card_id, a.worker_code)
        if card is None or worker is None:
            continue
        queues[worker.code].append(a.position)
        if not worker.present:
            add("absent", card.id, worker.code)
        if not competent(worker, card):
            add("skill", card.id, worker.code)
        elif not (keeps(worker, card) or duties.can_take(worker, card)):
            add("machine", card.id, worker.code)
        if card.id in held_back:
            add("blocked", card.id, worker.code)
    for code, positions in queues.items():
        if len(set(positions)) != len(positions):
            add("position", worker_code=code)

    for u in proposal.unassigned:
        if u.card_id not in cards:
            add("unknown_card", u.card_id)

    for worker in snapshot.workers:
        # ADR 0013 : un lot en cours ne bouge pas, sauf si son ouvrière est absente.
        if worker.current_card_id is None or not worker.present:
            continue
        a = assigned.get(worker.current_card_id)
        first = min(
            (x.position for x in proposal.assignments if x.worker_code == worker.code),
            default=None,
        )
        if a is None or a.worker_code != worker.code or a.position != first:
            add("in_progress_moved", worker.current_card_id, worker.code)

    # ADR 0019 : un lot en pause reste à son ouvrière ; si elle est présente, il passe avant
    # ses cartes à faire. Si elle est absente, il attend ou va à une autre (ADR 0021).
    for card in cards.values():
        if card.status != "paused" or card.held_by is None or card.id in held_back:
            continue
        a = assigned.get(card.id)
        holder = workers.get(card.held_by)
        if a is None:
            if holder is not None and holder.present:
                add("paused_moved", card.id, card.held_by)
            continue
        if a.worker_code != card.held_by:
            if holder is not None and holder.present:
                add("paused_moved", card.id, a.worker_code)
            continue
        todo_positions = [
            x.position
            for x in proposal.assignments
            if x.worker_code == a.worker_code
            and x.card_id in cards
            and cards[x.card_id].status == "todo"
        ]
        if any(p < a.position for p in todo_positions):
            add("paused_moved", card.id, a.worker_code)

    unassigned_ids = {u.card_id for u in proposal.unassigned}
    put_aside = {u.card_id for u in proposal.unassigned if u.held}
    for card in cards.values():
        previous = _previous_step(cards, card)
        a = assigned.get(card.id)
        if a is not None and previous is not None:
            prev = assigned.get(previous.id)
            if prev is None or (prev.worker_code == a.worker_code and prev.position >= a.position):
                add("operation_order", card.id, a.worker_code)
        if a is None:
            if card.status == "paused" and card.id not in held_back:
                continue  # traité plus haut (ADR 0019)
            nobody = not any(w.present and duties.can_take(w, card) for w in workers.values())
            waiting = previous is not None and previous.id not in assigned
            allowed = nobody or waiting or card.id in held_back or card.id in put_aside
            if card.id not in unassigned_ids or not allowed:
                add("forgotten", card.id)
    return violations
