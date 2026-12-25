"""Plan de la semaine passée, le même pour les deux démarches.

Copie du plan simple que la semaine de démo utilisait avant le planificateur en code : c'est lui qui
donnait la journée chargée de la simulation du 22 décembre 2026 (33 cartes ouvertes). Sans lui, les
deux versions du code n'arrivent pas au même matin et leurs chiffres ne se comparent pas.
"""

from atelier.planning.schemas import CardView, PlannedCard, PlanProposal, Snapshot, UnassignedCard
from atelier.planning.stations import Stations, work_of

CUT_MINUTES_PER_PIECE = 2
REASON = "bloquée, étape d'avant en attente, ou personne ne sait la faire"


def propose(snapshot: Snapshot) -> PlanProposal:
    """Plan simple, que le code vérifie comme les autres : cartes en cours, puis en pause, puis
    coupes (elles alimentent l'atelier), urgence et échéance ; chacune va à l'ouvrière présente
    et compétente la moins chargée."""
    present = [w for w in snapshot.workers if w.present]
    runner = {w.current_card_id: w.code for w in present if w.current_card_id is not None}
    load = {w.code: 0 for w in present}
    queue = {w.code: 0 for w in present}
    stations = Stations(snapshot)

    def rank(card: CardView) -> tuple[object, ...]:
        state = 0 if card.id in runner else 1 if card.status == "paused" else 2
        lot = (card.order_id, card.batch_number or 0, card.step or 0, card.id)
        return (state, card.kind != "cutting", not card.urgent, card.due_date, *lot)

    assigned: list[PlannedCard] = []
    unassigned: list[UnassignedCard] = []
    waiting: set[tuple[object, ...]] = set()  # lots dont une étape reste sans ouvrière
    for card in sorted(snapshot.cards, key=rank):
        lot = (card.order_id, card.variant, card.batch_number)
        able = [w.code for w in present if stations.can_take(w, card)]
        worker: str | None = None
        if card.id in runner:
            worker = runner[card.id]
        elif card.blocked or (card.kind == "batch" and lot in waiting):
            worker = None
        elif card.status == "paused" and card.held_by in load:
            worker = card.held_by
        elif able:
            worker = min(able, key=lambda code: (load[code], code))
        if worker is None:
            if card.kind == "batch":
                waiting.add(lot)
            unassigned.append(UnassignedCard(card_id=card.id, reason=REASON))
            continue
        stations.take(worker, work_of(card))
        assigned.append(PlannedCard(card_id=card.id, worker_code=worker, position=queue[worker]))
        queue[worker] += 1
        load[worker] += card.estimated_minutes or CUT_MINUTES_PER_PIECE * card.quantity
    return PlanProposal(assignments=assigned, unassigned=unassigned)
