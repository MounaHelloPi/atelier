"""Planificateur en code (ADR 0038) : même photo, même vérificateur que l'agent, sans modèle.

Les cartes sont prises une à une : celle qui peut commencer le plus tôt et, à égalité, la plus
prioritaire ; elle va à l'ouvrière présente et compétente qui peut la commencer le plus tôt. Une
étape qui attend la précédente, même urgente, ne retient donc personne : celle qui est libre fait
d'abord un travail déjà prêt (ADR 0047). Le temps estimé d'une carte est le même pour toutes
(ADR 0024) : aucune vitesse par ouvrière n'entre dans le calcul. Même entrée, même plan : une
décision se rejoue sans rien appeler.

Travail choisi pour la journée (ADR 0042) : les cartes choisies passent dans l'ordre voulu par la
propriétaire, avant l'ordre des règles ; les autres attendent, sauf celles déjà commencées.

Demandes faites en refusant un plan (ADR 0050) : une commande d'abord, une ouvrière à soulager, un
lot gardé par la même (sauf si la carte finirait alors après l'échéance ; elle va dans ce cas à
celle qui la finit le plus tôt). Sans elles, le même atelier redonnerait le plan refusé.

Machines (ADR 0060) : le plan part des habitudes ; à début égal, une carte va à celle dont c'est la
machine habituelle. Si une ouvrière reste sans travail parce que les machines sont prises, le code
essaie de lui donner celle d'une autre, et garde l'essai seulement si tout avance mieux.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from atelier.clock import from_local, to_local
from atelier.i18n import translate
from atelier.planning.rules import Criterion, Rules
from atelier.planning.schemas import (
    NO_WISH,
    CardView,
    PlannedCard,
    PlanProposal,
    Snapshot,
    UnassignedCard,
    Wishes,
)
from atelier.planning.stations import Stations, competent, knows, work_of

# La coupe n'a pas de temps estimé dans la fiche : valeur commune, écrite à un seul endroit.
CUT_MINUTES_PER_PIECE = 2
# Une journée de travail, pauses déduites : 7 h 30 (décision du 25 décembre 2026, ADR 0061).
WORKDAY_MINUTES = 450

Lot = tuple[int, str, int | None]


def full_minutes(card: CardView) -> int:
    """Temps estimé du lot entier."""
    if card.estimated_minutes is not None:
        return card.estimated_minutes
    return CUT_MINUTES_PER_PIECE * card.quantity


def card_minutes(card: CardView) -> int:
    """Temps qui reste à prévoir : le lot entier, moins le temps déjà passé (ADR 0070). Un lot pas
    fini garde au moins un dixième de son temps, même s'il a déjà pris plus que prévu."""
    full = full_minutes(card)
    return max(full - card.worked_minutes, math.ceil(full / 10))


@dataclass(frozen=True)
class _Draft:
    proposal: PlanProposal
    # Ce qui compte pour comparer deux essais : cartes sans ouvrière, retards, somme des fins.
    score: tuple[int, int, int]


def build_plan(
    snapshot: Snapshot, rules: Rules, *, wishes: Wishes = NO_WISH, locale: str = "fr"
) -> PlanProposal:
    reserved: dict[int, str] = {}  # machines données à une autre que celle de l'habitude
    best = _draft(snapshot, rules, wishes, locale, reserved)
    while (found := _better(snapshot, rules, wishes, locale, reserved, best)) is not None:
        reserved, best = found
    return best.proposal


def _better(
    snapshot: Snapshot,
    rules: Rules,
    wishes: Wishes,
    locale: str,
    reserved: dict[int, str],
    best: _Draft,
) -> tuple[dict[int, str], _Draft] | None:
    """Premier essai meilleur que `best` : une ouvrière sans travail reçoit la machine d'une autre.
    Sans machine notée, ou si toutes ont du travail, rien n'est essayé."""
    loaded = {a.worker_code for a in best.proposal.assignments}
    taken = {u.machine_id for u in best.proposal.machines}
    for worker in snapshot.workers:
        if not worker.present or worker.code in loaded or worker.code in wishes.spared_workers:
            continue
        for m in snapshot.machines:
            if not knows(worker, m.operation) or m.id not in taken or m.used_by is not None:
                continue
            tried = {**reserved, m.id: worker.code}
            draft = _draft(snapshot, rules, wishes, locale, tried)
            if draft.score < best.score:
                return tried, draft
    return None


def _draft(
    snapshot: Snapshot, rules: Rules, wishes: Wishes, locale: str, reserved: Mapping[int, str]
) -> _Draft:
    asked = {order_id: place for place, order_id in enumerate(wishes.first_orders)}
    present = [w for w in snapshot.workers if w.present]
    stations = Stations(snapshot, reserved=reserved)
    runner = {w.current_card_id: w.code for w in present if w.current_card_id is not None}
    busy = {w.code: 0 for w in present}  # minutes avant d'être libre, attentes comprises
    queue = {w.code: 0 for w in present}

    def kept_by(card: CardView) -> str | None:
        """Ouvrière présente à qui la carte appartient déjà (ADR 0013, ADR 0019)."""
        if card.id in runner:
            return runner[card.id]
        if card.status == "paused" and card.held_by in busy:
            return card.held_by
        return None

    def rank(card: CardView) -> tuple[object, ...]:
        state = 0 if card.id in runner else 1 if kept_by(card) else 2
        keys: dict[Criterion, object] = {
            Criterion.URGENT: not card.urgent,
            Criterion.DUE_DATE: card.due_date,
        }
        # À priorité égale, la coupe d'abord : elle donne du travail aux autres.
        work = (card.kind != "cutting", card.order_id, card.batch_number or 0, card.variant)
        chosen = math.inf if card.choice is None else card.choice
        first = asked.get(card.order_id, len(asked))
        return (
            state,
            first,
            chosen,
            *(keys[c] for c in rules.ranking),
            *work,
            card.step or 0,
            card.id,
        )

    assigned: list[PlannedCard] = []
    unassigned: list[UnassignedCard] = []
    stuck: set[Lot] = set()  # lots dont une étape reste sans ouvrière
    lot_ready: dict[Lot, int] = {}  # fin de la dernière étape placée du lot
    lot_worker: dict[Lot, str] = {}  # ouvrière de la dernière étape placée du lot
    ends: dict[int, int] = {}  # fin de chaque carte placée

    def lot_of(card: CardView) -> Lot:
        return (card.order_id, card.variant, card.batch_number)

    def choose(card: CardView) -> tuple[str | None, int]:
        """Ouvrière qui peut commencer la carte le plus tôt, puis celle dont c'est la machine, puis
        la moins occupée ; et quand."""
        batch = card.kind == "batch"
        after = lot_ready.get(lot_of(card), 0) if batch else 0
        able = wishes.allowed([w.code for w in present if stations.can_take(w, card)])
        worker = kept_by(card)
        if worker is None and able:
            work = work_of(card)
            worker = min(
                able,
                key=lambda code: (
                    max(busy[code], after),
                    not stations.usual(code, work),
                    busy[code],
                    code,
                ),
            )
            same = lot_worker.get(lot_of(card), card.previous_worker) if batch else None
            if wishes.same_worker and same in able:
                end = max(busy[same], after) + card_minutes(card)
                if not _is_late(snapshot, card.due_date, end):
                    worker = same
        return worker, after if worker is None else max(busy[worker], after)

    def next_card(left: list[CardView]) -> CardView:
        """`left` est trié par priorité : `min` garde la première carte à début égal."""
        if kept_by(left[0]):
            return left[0]
        first: dict[Lot, int] = {}  # première étape de chaque lot encore à placer
        for card in left:
            if card.kind == "batch":
                lot, step = lot_of(card), card.step or 0
                first[lot] = min(first.get(lot, step), step)
        ready = [c for c in left if c.kind != "batch" or first[lot_of(c)] == (c.step or 0)]
        return min(ready, key=lambda c: choose(c)[1])

    left = sorted(snapshot.cards, key=rank)
    while left:
        card = next_card(left)
        left.remove(card)
        lot = lot_of(card)
        is_batch = card.kind == "batch"
        able = [w.code for w in present if stations.can_take(w, card)]
        blocked = card.blocked is not None and card.id not in runner
        waiting = is_batch and lot in stuck
        worker, start = choose(card)
        held = kept_by(card) is None and not blocked and snapshot.set_aside(card)
        if held or blocked or (waiting and card.id not in runner):
            worker = None
        if worker is None:
            if blocked:
                cause = translate(locale, f"blockage.cause.{card.blocked}")
                reason = translate(locale, "plan.reason.blocked", cause=cause)
            elif held:
                reason = translate(locale, "plan.reason.not_chosen")
            elif waiting and able:
                reason = translate(locale, "plan.reason.waiting")
            elif any(competent(w, card) for w in present):
                reason = translate(locale, "plan.reason.machines")
            else:
                reason = translate(locale, "plan.reason.nobody")
            if is_batch:
                stuck.add(lot)
            unassigned.append(UnassignedCard(card_id=card.id, reason=reason, held=held))
            continue
        stations.take(worker, work_of(card))
        ends[card.id] = busy[worker] = start + card_minutes(card)
        if is_batch:
            lot_ready[lot] = ends[card.id]
            lot_worker[lot] = worker
        assigned.append(PlannedCard(card_id=card.id, worker_code=worker, position=queue[worker]))
        queue[worker] += 1
    alerts = _delay_alerts(snapshot, ends, locale)
    proposal = PlanProposal(
        assignments=assigned, unassigned=unassigned, alerts=alerts, machines=stations.uses()
    )
    return _Draft(proposal, (len(unassigned), len(alerts), sum(ends.values())))


def _is_late(snapshot: Snapshot, due: date, minutes: int) -> bool:
    """Vrai si un travail fini dans `minutes` dépasse le dernier jour de l'échéance."""
    limit = from_local(datetime.combine(due + timedelta(days=1), time.min))
    return snapshot.at + timedelta(minutes=minutes) > limit


def _delay_alerts(snapshot: Snapshot, ends: dict[int, int], locale: str) -> list[str]:
    """Une alerte par ordre qui finirait après son échéance, même en travaillant sans pause ni
    nuit : les horaires de l'atelier ne sont pas connus, l'alerte ne se trompe donc que par
    défaut. Une carte sans ouvrière est déjà signalée avec sa raison."""
    able: dict[str, int] = {}
    for worker in snapshot.workers:
        if worker.present:
            for operation in worker.operations:
                able[operation] = able.get(operation, 0) + 1
    stations = Stations(snapshot)
    able = {operation: stations.workers_at_once(operation, n) for operation, n in able.items()}
    finish: dict[int, int] = {}
    for card in snapshot.cards:
        if card.id not in ends:
            continue
        # Après la coupe, les lots n'existent pas encore : au mieux, l'opération la plus longue
        # est partagée entre toutes celles qui savent la faire.
        after = [math.ceil(s.minutes / able[s.operation]) for s in card.next if s.operation in able]
        end = ends[card.id] + max(after, default=0)
        finish[card.order_id] = max(finish.get(card.order_id, 0), end)
    alerts = []
    due_dates = {c.order_id: c.due_date for c in snapshot.cards}
    for order_id, minutes in sorted(finish.items()):
        due = due_dates[order_id]
        if _is_late(snapshot, due, minutes):
            local_end = to_local(snapshot.at + timedelta(minutes=minutes))
            alerts.append(
                translate(
                    locale,
                    "plan.alert.late",
                    order=order_id,
                    due=f"{due:%d/%m/%Y}",
                    end=f"{local_end:%d/%m/%Y}",
                    time=f"{local_end:%H:%M}",
                )
            )
    return alerts
