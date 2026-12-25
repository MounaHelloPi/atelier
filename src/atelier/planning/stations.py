"""Qui prend quelle machine dans un plan (ADR 0060).

Une machine va à une seule ouvrière dans tout le plan : deux ne se la partagent jamais. Une ouvrière
peut en avoir une par travail. On part de l'habitude notée à l'écran « Machines », et on s'en écarte
seulement quand la machine sert à une autre. Un travail sans machine notée n'a pas de limite.

La même règle sert au planificateur, au vérificateur, aux gestes de la propriétaire et aux écrans.
"""

from collections.abc import Iterable, Mapping

from atelier.planning.schemas import (
    CardView,
    MachineUse,
    MachineView,
    PlannedCard,
    PlanProposal,
    Snapshot,
    WorkerView,
)

Work = str | None  # code de l'opération ; None : la coupe


def work_of(card: CardView) -> Work:
    return None if card.kind == "cutting" else card.operation


def knows(worker: WorkerView, work: Work) -> bool:
    return worker.can_cut if work is None else work in worker.operations


def competent(worker: WorkerView, card: CardView) -> bool:
    if card.kind != "cutting" and card.operation is None:
        return False
    return knows(worker, work_of(card))


def keeps(worker: WorkerView, card: CardView) -> bool:
    """Travail qu'elle a déjà commencé : il lui reste, même sans machine libre."""
    return worker.current_card_id == card.id or (
        card.status == "paused" and card.held_by == worker.code
    )


class Stations:
    """Machines en marche et ouvrière qui a chacune. `keep` : partage à garder ; une ligne devenue
    impossible (machine en panne, déjà prise) est ignorée. `reserved` : machine gardée pour une."""

    def __init__(
        self,
        snapshot: Snapshot,
        keep: Iterable[MachineUse] = (),
        reserved: Mapping[int, str] | None = None,
    ) -> None:
        self._machines = {m.id: m for m in snapshot.machines}
        self._works = {m.operation for m in snapshot.machines}
        self._present = {w.code for w in snapshot.workers if w.present}
        self._reserved = {m.id: m.used_by for m in snapshot.machines if m.used_by is not None}
        self._reserved |= reserved or {}
        self._holder: dict[int, str] = {}
        self._of: dict[tuple[str, Work], int] = {}
        for use in keep:
            machine = self._machines.get(use.machine_id)
            if machine is None or use.machine_id in self._holder:
                continue
            if self._reserved.get(machine.id, use.worker_code) == use.worker_code:
                self._give(machine, use.worker_code)

    def _give(self, machine: MachineView, code: str) -> None:
        if (code, machine.operation) not in self._of:
            self._holder[machine.id] = code
            self._of[code, machine.operation] = machine.id

    def _best(self, code: str, work: Work) -> MachineView | None:
        """La machine libre à lui donner : la sienne d'habitude, puis celle de personne."""

        def rank(m: MachineView) -> tuple[bool, bool, bool, int]:
            others = m.worker is not None and m.worker in self._present
            return (self._reserved.get(m.id) != code, m.worker != code, others, m.id)

        free = (
            m
            for m in self._machines.values()
            if m.operation == work
            and m.id not in self._holder
            and self._reserved.get(m.id, code) == code
        )
        return min(free, key=rank, default=None)

    def of(self, code: str, work: Work) -> int | None:
        return self._of.get((code, work))

    def holder(self, machine_id: int) -> str | None:
        return self._holder.get(machine_id)

    def allows(self, code: str, work: Work) -> bool:
        """Elle a une machine pour ce travail, ou il en reste une libre."""
        if work not in self._works or (code, work) in self._of:
            return True
        return self._best(code, work) is not None

    def equipped(self, code: str, card: CardView) -> bool:
        """Le plan lui a donné la machine qu'il faut pour cette carte, s'il en faut une."""
        work = work_of(card)
        return work not in self._works or (code, work) in self._of

    def usual(self, code: str, work: Work) -> bool:
        """Sa machine d'habitude (ou gardée pour elle) est à elle ou libre."""
        known = self._of.get((code, work))
        machine = self._machines[known] if known is not None else self._best(code, work)
        return machine is not None and code in (machine.worker, self._reserved.get(machine.id))

    def take(self, code: str, work: Work) -> None:
        if (code, work) not in self._of and (machine := self._best(code, work)) is not None:
            self._give(machine, code)

    def can_take(self, worker: WorkerView, card: CardView) -> bool:
        return competent(worker, card) and self.allows(worker.code, work_of(card))

    def workers_at_once(self, work: Work, able: int) -> int:
        """Combien peuvent faire ce travail en même temps."""
        count = sum(m.operation == work for m in self._machines.values())
        return min(able, count) if count else able

    def uses(self) -> list[MachineUse]:
        return [
            MachineUse(machine_id=machine_id, worker_code=code)
            for machine_id, code in sorted(self._holder.items())
        ]


def share(
    snapshot: Snapshot, assignments: Iterable[PlannedCard], keep: Iterable[MachineUse] = ()
) -> Stations:
    """Partage des machines pour des cartes déjà données. `keep` : partage actuel, gardé tant que
    l'ouvrière a encore ce travail. Le travail commencé est servi d'abord, puis les habitudes."""
    cards = {c.id: c for c in snapshot.cards}
    workers = {w.code: w for w in snapshot.workers}
    started: dict[tuple[str, Work], bool] = {}
    for a in assignments:
        card, worker = cards.get(a.card_id), workers.get(a.worker_code)
        if card is not None and worker is not None:
            pair = (worker.code, work_of(card))
            started[pair] = started.get(pair, False) or keeps(worker, card)
    works = {m.id: m.operation for m in snapshot.machines}
    stations = Stations(
        snapshot,
        [u for u in keep if (u.worker_code, works.get(u.machine_id)) in started],
    )
    pairs = sorted(started, key=lambda pair: (not started[pair], pair[0], pair[1] or ""))
    for code, work in [p for p in pairs if stations.usual(*p)]:
        stations.take(code, work)
    for code, work in pairs:
        stations.take(code, work)
    return stations


def with_machines(snapshot: Snapshot, proposal: PlanProposal) -> PlanProposal:
    """Le plan avec ses machines, pour celui qui ne les choisit pas (plan à la main, agent)."""
    uses = share(snapshot, proposal.assignments, proposal.machines).uses()
    return proposal.model_copy(update={"machines": uses})
