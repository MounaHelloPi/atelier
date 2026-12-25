"""Gestes de la propriétaire sur un plan proposé (tâche 8.5, ADR 0042) : donner une carte, la
remettre sans ouvrière, tout répartir. Fonctions pures : elles rendent un nouveau plan, que le
vérificateur contrôle ensuite comme les autres."""

from atelier.i18n import translate
from atelier.planning.planner import card_minutes
from atelier.planning.rules import Criterion, Rules
from atelier.planning.schemas import (
    NO_WISH,
    CardView,
    MachineUse,
    PlannedCard,
    PlanProposal,
    Snapshot,
    UnassignedCard,
    Wishes,
)
from atelier.planning.stations import Stations, competent, keeps, knows, share, work_of


class Board:
    """Files d'attente par ouvrière, faciles à modifier. Les cartes finies depuis en sortent."""

    def __init__(self, snapshot: Snapshot, proposal: PlanProposal) -> None:
        self.snapshot = snapshot
        self.alerts = proposal.alerts
        self.uses = list(proposal.machines)  # partage à garder tant qu'il reste possible
        self.cards = {c.id: c for c in snapshot.cards}
        self.queues: dict[str, list[int]] = {}
        for a in sorted(proposal.assignments, key=lambda a: a.position):
            if a.card_id in self.cards:
                self.queues.setdefault(a.worker_code, []).append(a.card_id)
        self._drop_impossible()
        self._put_started_work_first()

    def _drop_impossible(self) -> None:
        """Une ouvrière partie, un savoir-faire retiré, plus de machine pour elle ou un blocage :
        la carte et la suite de son lot redeviennent « Sans ouvrière »."""
        workers = {w.code: w for w in self.snapshot.workers}
        stations = self.stations()
        for code, queue in list(self.queues.items()):
            worker = workers.get(code)
            for card_id in list(queue):
                card = self.cards[card_id]
                if worker is not None and worker.current_card_id == card_id and worker.present:
                    continue
                able = worker is not None and worker.present
                able = able and (
                    keeps(worker, card)
                    or (competent(worker, card) and stations.equipped(code, card))
                )
                if not able or card.blocked is not None:
                    self.put_aside(card_id)

    def _put_started_work_first(self) -> None:
        """L'atelier a pu avancer depuis le plan : un travail commencé reste à celle qui l'a
        commencé, en tête de sa file (ADR 0013 et 0019)."""
        for worker in self.snapshot.workers:
            if not worker.present:
                continue
            started = [
                c.id
                for c in self.snapshot.cards
                if c.status == "paused" and c.held_by == worker.code and c.blocked is None
            ]
            if worker.current_card_id in self.cards:
                started.insert(0, worker.current_card_id)
            for card_id in started:
                self.remove(card_id)
            if started:
                self.queues[worker.code] = [*started, *self.queues.get(worker.code, [])]

    def _steps(self, card: CardView) -> list[CardView]:
        """Les étapes ouvertes du même lot, dans l'ordre ; une coupe ou une retouche est seule."""
        if card.kind != "batch":
            return [card]
        lot = (card.order_id, card.variant, card.batch_number)
        same = [
            c
            for c in self.snapshot.cards
            if c.kind == "batch" and (c.order_id, c.variant, c.batch_number) == lot
        ]
        return sorted(same, key=lambda c: c.step or 0)

    def later(self, card: CardView) -> list[int]:
        return [c.id for c in self._steps(card) if (c.step or 0) > (card.step or 0)]

    def before(self, card: CardView) -> int | None:
        """Étape précédente du lot, si elle n'est pas finie."""
        found = [c.id for c in self._steps(card) if (c.step or 0) < (card.step or 0)]
        return found[-1] if found else None

    def planned(self) -> list[PlannedCard]:
        return [
            PlannedCard(card_id=card_id, worker_code=code, position=rank)
            for code, queue in self.queues.items()
            for rank, card_id in enumerate(queue)
        ]

    def stations(self) -> Stations:
        """Machines des ouvrières pour les cartes qu'elles ont maintenant."""
        return share(self.snapshot, self.planned(), self.uses)

    def use_machine(self, machine_id: int, worker_code: str) -> bool:
        """Donne une machine à une autre pour ce plan, sans toucher à l'habitude. Si elles ont le
        même travail, elles échangent leurs machines ; sinon elle reprend la machine et le travail
        prévu dessus. Faux, et rien ne change : c'est impossible."""
        machine = next((m for m in self.snapshot.machines if m.id == machine_id), None)
        worker = next((w for w in self.snapshot.workers if w.code == worker_code), None)
        if machine is None or worker is None or not worker.present:
            return False
        if not knows(worker, machine.operation):
            return False
        stations, work = self.stations(), machine.operation
        before, left = stations.holder(machine_id), stations.of(worker_code, work)
        in_use = {m.id for m in self.snapshot.machines if m.used_by is not None}
        if before == worker_code:
            return True
        if machine_id in in_use or left in in_use or (before is None and left is None):
            return False
        if left is None and before is not None:
            for card_id in list(self.queues.get(before, [])):
                card = self.cards[card_id]
                if work_of(card) == work and card.status == "todo":
                    self.give(card_id, worker_code)
        moved = {machine_id, left}
        self.uses = [u for u in stations.uses() if u.machine_id not in moved]
        self.uses.append(MachineUse(machine_id=machine_id, worker_code=worker_code))
        if left is not None and before is not None:
            self.uses.append(MachineUse(machine_id=left, worker_code=before))
        return True

    def assigned(self) -> set[int]:
        return {card_id for queue in self.queues.values() for card_id in queue}

    def remove(self, card_id: int) -> None:
        for queue in self.queues.values():
            if card_id in queue:
                queue.remove(card_id)

    def give(self, card_id: int, worker_code: str, position: int | None = None) -> None:
        """Sans `position` : à la fin de la file, mais avant la suite du même lot. Une carte à
        faire ne passe jamais devant un travail commencé."""
        self.remove(card_id)
        queue = self.queues.setdefault(worker_code, [])
        card = self.cards.get(card_id)
        if position is None:
            after = self.later(card) if card else []
            position = next((i for i, c in enumerate(queue) if c in after), len(queue))
        if card is not None and card.status == "todo":
            position = max(position, sum(self.cards[c].status != "todo" for c in queue))
        queue.insert(position, card_id)

    def put_aside(self, card_id: int) -> None:
        """La suite du lot attend aussi : elle ne peut pas passer avant."""
        for other in [card_id, *self.later(self.cards[card_id])]:
            self.remove(other)

    def proposal(self, locale: str) -> PlanProposal:
        """Le plan, et la raison de chaque carte sans ouvrière."""
        assigned = self.assigned()
        present = [w for w in self.snapshot.workers if w.present]
        stations = self.stations()
        unassigned = []
        for card in self.snapshot.cards:
            if card.id in assigned:
                continue
            held = False
            if card.blocked is not None:
                cause = translate(locale, f"blockage.cause.{card.blocked}")
                reason = translate(locale, "plan.reason.blocked", cause=cause)
            elif not any(competent(w, card) for w in present):
                reason = translate(locale, "plan.reason.nobody")
            elif not any(stations.can_take(w, card) for w in present):
                reason = translate(locale, "plan.reason.machines")
            elif self.before(card) not in assigned | {None}:
                reason = translate(locale, "plan.reason.waiting")
            else:
                held = True
                aside = self.snapshot.set_aside(card)
                reason = translate(locale, f"plan.reason.{'not_chosen' if aside else 'to_give'}")
            unassigned.append(UnassignedCard(card_id=card.id, reason=reason, held=held))
        return PlanProposal(
            assignments=self.planned(),
            unassigned=unassigned,
            alerts=self.alerts,
            machines=stations.uses(),
        )


def fill(board: Board, rules: Rules, wishes: Wishes = NO_WISH) -> None:
    """« Tout répartir » : donne ce qui reste, sans toucher à ce qui est déjà placé. Les cartes
    que la propriétaire n'a pas choisies pour aujourd'hui attendent toujours."""
    present = [w for w in board.snapshot.workers if w.present]
    stations = board.stations()
    busy = {
        w.code: sum(card_minutes(board.cards[c]) for c in board.queues.get(w.code, []))
        for w in present
    }

    def rank(card: CardView) -> tuple[object, ...]:
        keys: dict[Criterion, object] = {
            Criterion.URGENT: not card.urgent,
            Criterion.DUE_DATE: card.due_date,
        }
        chosen = card.choice if card.choice is not None else len(board.cards)
        work = (card.kind != "cutting", card.order_id, card.batch_number or 0, card.variant)
        return (chosen, *(keys[c] for c in rules.ranking), *work, card.step or 0, card.id)

    for card in sorted(board.snapshot.cards, key=rank):
        assigned = board.assigned()
        ready = board.before(card) in assigned | {None}
        if card.id in assigned or card.blocked or board.snapshot.set_aside(card) or not ready:
            continue
        able = wishes.allowed([w.code for w in present if stations.can_take(w, card)])
        if able:
            work = work_of(card)
            code = min(able, key=lambda c: (busy[c], not stations.usual(c, work), c))
            stations.take(code, work)
            board.give(card.id, code)
            busy[code] += card_minutes(card)
    board.uses = stations.uses()
