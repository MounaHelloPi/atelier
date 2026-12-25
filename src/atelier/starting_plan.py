"""Plan de la semaine déjà passée des données de départ, figé.

Cette semaine garde sa propre règle, celle du planificateur d'avant l'ADR 0047 (chaque carte à celle
qui est libre le plus tôt, dans l'ordre strict des priorités) : améliorer le planificateur ne change
pas les données de départ. Les plans demandés dans l'atelier, eux, viennent du vrai planificateur
(`atelier.planning.planner`).
"""

from atelier.planning.planner import card_minutes
from atelier.planning.schemas import CardView, PlannedCard, PlanProposal, Snapshot, UnassignedCard
from atelier.planning.stations import Stations, work_of

Lot = tuple[int, str, int | None]
REASON = "Pas d'ouvrière pour cette carte."  # plans passés : ne s'affiche plus nulle part


def past_plan(snapshot: Snapshot) -> PlanProposal:
    present = [w for w in snapshot.workers if w.present]
    runner = {w.current_card_id: w.code for w in present if w.current_card_id is not None}
    busy = {w.code: 0 for w in present}
    queue = {w.code: 0 for w in present}
    stations = Stations(snapshot)

    def kept_by(card: CardView) -> str | None:
        held = card.held_by if card.status == "paused" and card.held_by in busy else None
        return runner.get(card.id, held)

    def rank(card: CardView) -> tuple[object, ...]:
        state = 0 if card.id in runner else 1 if kept_by(card) else 2
        lot = (card.order_id, card.batch_number or 0, card.variant, card.step or 0, card.id)
        return (state, not card.urgent, card.due_date, card.kind != "cutting", *lot)

    assigned: list[PlannedCard] = []
    unassigned: list[UnassignedCard] = []
    ready: dict[Lot, int] = {}
    stuck: set[Lot] = set()
    for card in sorted(snapshot.cards, key=rank):
        batch = card.kind == "batch"
        lot = (card.order_id, card.variant, card.batch_number)
        able = [w.code for w in present if stations.can_take(w, card)]
        worker = kept_by(card) or min(able, key=lambda code: (busy[code], code), default=None)
        if card.id not in runner and (card.blocked or (batch and lot in stuck)):
            worker = None
        if worker is None:
            if batch:
                stuck.add(lot)
            unassigned.append(UnassignedCard(card_id=card.id, reason=REASON))
            continue
        busy[worker] = max(busy[worker], ready.get(lot, 0) if batch else 0) + card_minutes(card)
        if batch:
            ready[lot] = busy[worker]
        stations.take(worker, work_of(card))
        assigned.append(PlannedCard(card_id=card.id, worker_code=worker, position=queue[worker]))
        queue[worker] += 1
    return PlanProposal(assignments=assigned, unassigned=unassigned)
