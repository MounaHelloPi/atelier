"""Cycle d'un plan : photo de l'atelier, plan du code (ADR 0038) tracé, vérification,
proposition, modification par la propriétaire, validation, repli manuel, rejeu.

Un plan refusé par la vérification n'est jamais enregistré comme plan : seule la
décision (entrée, sortie, violations) est tracée. Le plan validé reste suivi tant que
le nouveau n'est pas validé.
"""

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.blockages import cause_of, current_stops
from atelier.clock import workshop_day
from atelier.events import record_event
from atelier.i18n import translate
from atelier.llm.port import LanguageModel
from atelier.machines import free_if_unskilled, machines
from atelier.models import (
    PRODUCING,
    Assignment,
    Card,
    CardKind,
    CardStatus,
    Event,
    Machine,
    Operation,
    OrderStatus,
    OrderStep,
    Plan,
    PlanMachine,
    PlanningRules,
    PlanSource,
    PlanStatus,
    ProductionOrder,
    Punch,
    PunchKind,
    Skill,
    Worker,
)
from atelier.picks import card_ranks
from atelier.planning.agent import AgentResult, run_agent
from atelier.planning.moves import Board, fill
from atelier.planning.planner import build_plan
from atelier.planning.rules import RulesError, parse_rules
from atelier.planning.schemas import (
    NO_WISH,
    CardView,
    MachineUse,
    MachineView,
    NextStep,
    PlannedCard,
    PlanProposal,
    Snapshot,
    UnassignedCard,
    Violation,
    Wishes,
    WorkerView,
)
from atelier.planning.stations import with_machines
from atelier.planning.verifier import verify
from atelier.punching import (
    OperationTime,
    card_duration_seconds,
    current_card,
    exit_in_progress,
    is_available,
    operation_time,
    valid_punches,
)

# Règles de la propriétaire : un fichier du dépôt, modifié seulement par une PR passée à l'eval
# (ADR 0024, ADR 0053). Un texte différent de la version active en base en devient la version
# suivante à la première utilisation, tracée au journal.
RULES_FILE = Path(__file__).with_name("regles.txt")
DEFAULT_RULES = RULES_FILE.read_text(encoding="utf-8").strip()

_OPEN_ORDERS = (OrderStatus.LAUNCHED, OrderStatus.CUTTING, *PRODUCING)


class PlanRefusedError(ValueError):
    """Le plan viole au moins une règle vérifiée par le code."""

    def __init__(self, violations: list[Violation]) -> None:
        super().__init__(", ".join(v.code for v in violations))
        self.violations = violations


@dataclass
class Decision:
    event_id: int
    plan: Plan | None
    violations: list[Violation]
    error: str | None


# Règles ---------------------------------------------------------------------
def active_rules(session: Session, *, actor: str = "system") -> PlanningRules:
    """Version active des règles ; une nouvelle version si le fichier du dépôt a changé."""
    rules = session.query(PlanningRules).filter_by(active=True).one_or_none()
    text = DEFAULT_RULES.strip()
    if rules is not None and " ".join(rules.text.split()) == " ".join(text.split()):
        return rules
    last = session.query(PlanningRules).order_by(PlanningRules.version.desc()).first()
    version = last.version + 1 if last is not None else 1
    try:
        # Point de sauvegarde : si un autre écran vient d'enregistrer cette version, seul cet
        # ajout est annulé, et on lit la sienne.
        with session.begin_nested():
            return _add_rules(session, rules, version, text, actor=actor)
    except IntegrityError:
        return session.query(PlanningRules).filter_by(active=True).one()


def _add_rules(
    session: Session, replaced: PlanningRules | None, version: int, text: str, *, actor: str
) -> PlanningRules:
    previous = replaced.version if replaced is not None else None
    if replaced is not None:
        replaced.active = False
        session.flush()
    rules = PlanningRules(version=version, text=text, active=True)
    session.add(rules)
    session.flush()
    payload: dict[str, Any] = {"version": version}
    if previous is not None:
        payload["previous_version"] = previous
    record_event(
        session,
        kind="rules.activated",
        entity="planning_rules",
        entity_id=rules.id,
        actor=actor,
        payload=payload,
    )
    return rules


# Compétences ------------------------------------------------------------------
def set_skills(
    session: Session, worker: Worker, operation_ids: set[int], *, can_cut: bool, actor: str
) -> None:
    known = {op.id for op in session.query(Operation).filter(Operation.id.in_(operation_ids))}
    if known != operation_ids:
        raise ValueError("unknown operation")
    session.query(Skill).filter_by(worker_id=worker.id).delete()
    session.add_all(Skill(worker_id=worker.id, operation_id=op_id) for op_id in operation_ids)
    worker.can_cut = can_cut
    session.flush()
    free_if_unskilled(session, worker, actor=actor)
    record_event(
        session,
        kind="worker.skills_set",
        entity="worker",
        entity_id=worker.id,
        actor=actor,
        payload={"operation_ids": sorted(operation_ids), "can_cut": can_cut},
    )


# Photo de l'atelier -----------------------------------------------------------------
def build_snapshot(session: Session, at: datetime, *, min_batches: int) -> Snapshot:
    """Ouvrières par code, compétences, cartes ouvertes."""
    op_codes = {op.id: op.code for op in session.query(Operation)}
    skills: dict[int, list[str]] = {}
    for s in session.query(Skill):
        skills.setdefault(s.worker_id, []).append(op_codes[s.operation_id])
    workers = []
    busy_on: dict[int, int | None] = {}  # ouvrière -> opération de son lot en cours
    for w in session.query(Worker).filter_by(active=True).order_by(Worker.code):
        running = current_card(session, w)
        if running is not None:
            busy_on[w.id] = running.operation_id
        workers.append(
            WorkerView(
                code=w.code,
                present=is_available(session, w, at),
                operations=sorted(skills.get(w.id, [])),
                can_cut=w.can_cut,
                current_card_id=running.id if running else None,
                out=exit_in_progress(session, w, at) is not None,
            )
        )
    followed = current_plan(session)
    using = {use.machine_id: use.worker for use in (followed.machines if followed else [])}

    def in_use(machine: Machine) -> str | None:
        user = using.get(machine.id)
        if user is None or user.id not in busy_on or busy_on[user.id] != machine.operation_id:
            return None
        return user.code

    stations = [
        MachineView(
            id=m.id,
            operation=op_codes[m.operation_id] if m.operation_id else None,
            worker=m.worker.code if m.worker else None,
            used_by=in_use(m),
        )
        for m in sorted(machines(session), key=lambda m: m.id)
        if m.down_since is None
    ]
    codes = {w.id: w.code for w in session.query(Worker)}
    holders: dict[int, str] = {}
    for p in (
        valid_punches(session)
        .filter(Punch.kind == PunchKind.CARD_START, Punch.card_id.is_not(None))
        .order_by(Punch.at, Punch.id)
    ):
        if p.card_id is not None:
            holders[p.card_id] = codes[p.worker_id]
    stops = current_stops(session)
    rank_of = card_ranks(session, workshop_day(at))
    done = {
        (c.order_id, c.variant_id, c.batch_number, c.operation_id): c.id
        for c in session.query(Card).filter_by(kind=CardKind.BATCH, status=CardStatus.DONE)
    }

    def previous_worker(card: Card) -> str | None:
        """Lot dont l'étape précédente est finie : code de celle qui l'a faite."""
        if card.kind is not CardKind.BATCH:
            return None
        steps = [s.operation_id for s in sorted(card.order.steps, key=lambda s: s.position)]
        rank = steps.index(card.operation_id)
        if rank == 0:
            return None
        before = (card.order_id, card.variant_id, card.batch_number, steps[rank - 1])
        return holders.get(done[before]) if before in done else None

    cards = []
    times: dict[tuple[int, int], OperationTime] = {}  # calcul long : une fois par opération

    def minutes(order_step: OrderStep, quantity: int) -> int:
        key = (order_step.operation_id, order_step.estimated_seconds_per_piece)
        if key not in times:
            times[key] = operation_time(
                session, key[0], estimated_seconds_per_piece=key[1], min_batches=min_batches
            )
        return math.ceil(times[key].used_seconds_per_piece * quantity / 60)

    query = (
        session.query(Card)
        .join(ProductionOrder, Card.order_id == ProductionOrder.id)
        .filter(
            ProductionOrder.status.in_(_OPEN_ORDERS),
            Card.status.in_([CardStatus.TODO, CardStatus.IN_PROGRESS, CardStatus.PAUSED]),
        )
        .order_by(Card.id)
    )
    for card in query:
        order = card.order
        cause = cause_of(stops, card)
        step, estimate = None, card.estimated_minutes  # saisi pour une retouche
        if card.kind is CardKind.BATCH:
            order_step = next(s for s in order.steps if s.operation_id == card.operation_id)
            step = order_step.position
            estimate = minutes(order_step, card.quantity)
        coming = []
        if card.kind is CardKind.CUTTING:
            coming = [
                NextStep(operation=op_codes[s.operation_id], minutes=minutes(s, card.quantity))
                for s in order.steps
            ]
        cards.append(
            CardView(
                id=card.id,
                kind=card.kind.value,  # type: ignore[arg-type]
                order_id=order.id,
                urgent=order.urgent,
                due_date=order.due_date,
                variant=card.variant.sku if card.variant else "",
                operation=card.operation.code if card.operation else None,
                step=step,
                batch_number=card.batch_number,
                quantity=card.quantity,
                status=card.status.value,  # type: ignore[arg-type]
                estimated_minutes=estimate,
                held_by=holders.get(card.id) if card.status is CardStatus.PAUSED else None,
                blocked=cause.value if cause else None,
                next=coming,
                previous_worker=previous_worker(card),
                choice=rank_of(card) if rank_of else None,
                worked_minutes=(
                    card_duration_seconds(session, card, until=at) // 60
                    if card.id in holders
                    else 0
                ),
            )
        )
    return Snapshot(
        at=at, workers=workers, cards=cards, chosen=rank_of is not None, machines=stations
    )


def _agent_view(snapshot: Snapshot) -> Snapshot:
    """La photo sans les cartes que la propriétaire n'a pas choisies : l'agent ne planifie que le
    reste. Une carte commencée, ou gardée par une ouvrière présente, y figure toujours."""
    present = {w.code for w in snapshot.workers if w.present}
    cards = [
        c
        for c in snapshot.cards
        if not snapshot.set_aside(c) or c.status == "in_progress" or c.held_by in present
    ]
    return snapshot.model_copy(update={"cards": cards})


def _complete(snapshot: Snapshot, proposal: PlanProposal, locale: str) -> PlanProposal:
    """Ajoute au plan de l'agent les cartes qu'il n'a pas vues, marquées en attente. L'agent ne
    pose jamais cette marque lui-même (ADR 0042)."""
    seen = {c.id for c in _agent_view(snapshot).cards}
    reason = translate(locale, "plan.reason.not_chosen")
    kept = [UnassignedCard(card_id=u.card_id, reason=u.reason) for u in proposal.unassigned]
    kept += [
        UnassignedCard(card_id=c.id, reason=reason, held=True)
        for c in snapshot.cards
        if c.id not in seen
    ]
    return with_machines(snapshot, proposal.model_copy(update={"unassigned": kept, "machines": []}))


# Plans ----------------------------------------------------------------------------
def _latest(session: Session, status: PlanStatus) -> Plan | None:
    # Un index unique partiel empêche deux plans du même statut ; le plus récent sinon.
    return (
        session.query(Plan)
        .filter_by(status=status)
        .order_by(Plan.created_at.desc(), Plan.id.desc())
        .first()
    )


def current_plan(session: Session) -> Plan | None:
    return _latest(session, PlanStatus.VALIDATED)


def pending_plan(session: Session) -> Plan | None:
    return _latest(session, PlanStatus.PROPOSED)


def plan_as_proposal(plan: Plan) -> PlanProposal:
    return PlanProposal(
        assignments=[
            PlannedCard(card_id=a.card_id, worker_code=a.worker.code, position=a.position)
            for a in plan.assignments
        ],
        unassigned=[UnassignedCard.model_validate(u) for u in plan.unassigned],
        alerts=list(plan.alerts),
        machines=[
            MachineUse(machine_id=use.machine_id, worker_code=use.worker.code)
            for use in plan.machines
        ],
    )


def _trace(
    snapshot: Snapshot, proposal: PlanProposal, violations: list[Violation]
) -> dict[str, Any]:
    return {
        "snapshot": snapshot.model_dump(mode="json"),
        "proposal": proposal.model_dump(mode="json"),
        "violations": [v.model_dump(mode="json") for v in violations],
    }


def _store_plan(
    session: Session,
    proposal: PlanProposal,
    *,
    source: PlanSource,
    decision_event_id: int | None,
    actor: str,
) -> Plan:
    for previous in session.query(Plan).filter_by(status=PlanStatus.PROPOSED):
        previous.status = PlanStatus.SUPERSEDED
    session.flush()
    workers = {w.code: w.id for w in session.query(Worker)}
    plan = Plan(
        source=source,
        decision_event_id=decision_event_id,
        alerts=list(proposal.alerts),
        unassigned=[u.model_dump(mode="json") for u in proposal.unassigned],
        assignments=[
            Assignment(card_id=a.card_id, worker_id=workers[a.worker_code], position=a.position)
            for a in proposal.assignments
        ],
        machines=[
            PlanMachine(machine_id=u.machine_id, worker_id=workers[u.worker_code])
            for u in proposal.machines
        ],
    )
    session.add(plan)
    session.flush()
    record_event(
        session,
        kind="plan.proposed",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload={"source": source.value, "decision_event_id": decision_event_id},
    )
    return plan


@dataclass(frozen=True)
class PlanningInput:
    """Ce qui part vers l'agent : lu dans une transaction courte, avant l'appel au modèle."""

    rules_version: int
    rules_text: str
    snapshot: Snapshot


def prepare_planning(
    session: Session, *, at: datetime, min_batches: int, actor: str
) -> PlanningInput:
    rules = active_rules(session, actor=actor)
    return PlanningInput(
        rules_version=rules.version,
        rules_text=rules.text,
        snapshot=build_snapshot(session, at, min_batches=min_batches),
    )


def ask_agent(
    client: LanguageModel,
    planning: PlanningInput,
    *,
    max_steps: int,
    context: str | None = None,
) -> AgentResult:
    """Appel au modèle, hors de toute session : la base n'est pas verrouillée pendant ce temps."""
    return run_agent(
        client,
        rules=planning.rules_text,
        snapshot=_agent_view(planning.snapshot),
        max_steps=max_steps,
        context=context,
    )


def record_decision(
    session: Session,
    planning: PlanningInput,
    result: AgentResult,
    *,
    max_steps: int,
    actor: str,
    extra: dict[str, Any] | None = None,
    locale: str = "fr",
) -> Decision:
    """Trace la décision de l'agent (rejouable) et enregistre le plan s'il passe la vérification.
    `extra` : champs ajoutés à la trace (imprévu à l'origine de la demande, tâche 2.3)."""
    proposal = _complete(planning.snapshot, result.proposal, locale) if result.proposal else None
    violations = verify(planning.snapshot, proposal) if proposal else []
    accepted = proposal is not None and not violations
    event = record_event(
        session,
        kind="plan.decision",
        entity="plan",
        entity_id=0,
        actor="agent",
        payload={
            "model": result.model,
            "rules_version": planning.rules_version,
            "max_steps": max_steps,
            "steps": result.steps,
            **result.tokens(),
            "error": result.error,
            "snapshot": planning.snapshot.model_dump(mode="json"),
            "proposal": proposal.model_dump(mode="json") if proposal else None,
            "violations": [v.model_dump(mode="json") for v in violations],
            "accepted": accepted,
            "transcript": result.transcript,
            **(extra or {}),
        },
    )
    session.flush()
    plan = None
    if accepted and proposal is not None:
        plan = _store_plan(
            session,
            proposal,
            source=PlanSource.AGENT,
            decision_event_id=event.id,
            actor=actor,
        )
    return Decision(event_id=event.id, plan=plan, violations=violations, error=result.error)


def propose_plan(
    session: Session,
    client: LanguageModel,
    *,
    at: datetime,
    max_steps: int,
    min_batches: int,
    actor: str,
) -> Decision:
    """Raccourci (tests, scripts) : préparer, demander, tracer dans la même session."""
    planning = prepare_planning(session, at=at, min_batches=min_batches, actor=actor)
    result = ask_agent(client, planning, max_steps=max_steps)
    return record_decision(session, planning, result, max_steps=max_steps, actor=actor)


def plan_by_code(
    session: Session,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str = "fr",
    wishes: Wishes = NO_WISH,
) -> Decision:
    """Plan construit par le code (ADR 0038) : aucun appel au modèle, donc une seule
    transaction. Même vérification et même trace que l'agent ; `actor` a fait la demande.
    `wishes` : ce qu'elle a demandé en refusant le plan précédent (ADR 0050)."""
    planning = prepare_planning(session, at=at, min_batches=min_batches, actor=actor)
    proposal: PlanProposal | None = None
    error: str | None = None
    try:
        rules = parse_rules(planning.rules_text)
        proposal = build_plan(planning.snapshot, rules, wishes=wishes, locale=locale)
    except RulesError:
        error = "rules"
    violations = verify(planning.snapshot, proposal) if proposal else []
    accepted = proposal is not None and not violations
    event = record_event(
        session,
        kind="plan.decision",
        entity="plan",
        entity_id=0,
        actor="code",
        payload={
            "source": PlanSource.CODE.value,
            "rules_version": planning.rules_version,
            "wishes": wishes.model_dump(mode="json"),
            "error": error,
            "snapshot": planning.snapshot.model_dump(mode="json"),
            "proposal": proposal.model_dump(mode="json") if proposal else None,
            "violations": [v.model_dump(mode="json") for v in violations],
            "accepted": accepted,
        },
    )
    session.flush()
    plan = None
    if accepted and proposal is not None:
        plan = _store_plan(
            session, proposal, source=PlanSource.CODE, decision_event_id=event.id, actor=actor
        )
    return Decision(event_id=event.id, plan=plan, violations=violations, error=error)


_REPLAYABLE = {
    "plan.decision",
    "plan.manual",
    "plan.assignment_changed",
    "plan.filled",
    "plan.machine_changed",
    "plan.refreshed",
    "plan.validated",
}


def replay_decision(session: Session, event_id: int) -> list[Violation]:
    """Rejoue la vérification tracée (agent, plan manuel, modification, validation)."""
    event = session.get(Event, event_id)
    if event is None or event.kind not in _REPLAYABLE:
        raise LookupError(event_id)
    payload: dict[str, Any] = event.payload
    if payload.get("proposal") is None:
        return []
    snapshot = Snapshot.model_validate(payload["snapshot"])
    return verify(snapshot, PlanProposal.model_validate(payload["proposal"]))


def manual_plan(
    session: Session, proposal: PlanProposal, *, at: datetime, min_batches: int, actor: str
) -> Plan:
    """Repli manuel (modèle en panne) : même vérification que pour l'agent, tracée aussi."""
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    proposal = with_machines(snapshot, proposal)
    violations = verify(snapshot, proposal)
    if violations:
        raise PlanRefusedError(violations)
    event = record_event(
        session,
        kind="plan.manual",
        entity="plan",
        entity_id=0,
        actor=actor,
        payload=_trace(snapshot, proposal, violations),
    )
    session.flush()
    return _store_plan(
        session, proposal, source=PlanSource.MANUAL, decision_event_id=event.id, actor=actor
    )


def _rewrite(session: Session, plan: Plan, proposal: PlanProposal) -> None:
    """Met le plan proposé dans l'état de `proposal`, déjà vérifié."""
    workers = {w.code: w for w in session.query(Worker)}
    existing = {a.card_id: a for a in plan.assignments}
    kept = {a.card_id for a in proposal.assignments}
    for card_id, row in existing.items():
        if card_id not in kept:
            plan.assignments.remove(row)
    for a in proposal.assignments:
        worker = workers[a.worker_code]
        if a.card_id in existing:
            existing[a.card_id].worker, existing[a.card_id].position = worker, a.position
        else:
            plan.assignments.append(
                Assignment(card_id=a.card_id, worker=worker, position=a.position)
            )
    plan.unassigned = [u.model_dump(mode="json") for u in proposal.unassigned]
    taken = {u.machine_id: u.worker_code for u in proposal.machines}
    for use in list(plan.machines):
        if use.machine_id in taken:
            use.worker = workers[taken.pop(use.machine_id)]
        else:
            plan.machines.remove(use)
    for machine_id, code in taken.items():
        plan.machines.append(PlanMachine(machine_id=machine_id, worker=workers[code]))
    session.flush()


def change_assignment(
    session: Session,
    plan: Plan,
    card_id: int,
    worker_code: str | None,
    position: int | None = None,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str = "fr",
) -> None:
    """La propriétaire change une carte du plan proposé ; le code revérifie tout.
    `worker_code` : à qui la donner ; None : la remettre « Sans ouvrière », avec la suite du lot.
    `position` : place dans la file, les suivantes sont décalées ; None : à la fin."""
    if plan.status is not PlanStatus.PROPOSED:
        raise ValueError("plan is not pending")
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    board = Board(snapshot, plan_as_proposal(plan))
    if card_id not in board.cards:
        raise PlanRefusedError([Violation(code="unknown_card", card_id=card_id)])
    if worker_code is None:
        board.put_aside(card_id)
    else:
        board.give(card_id, worker_code, position)
    proposal = board.proposal(locale)
    violations = verify(snapshot, proposal)
    if violations:
        raise PlanRefusedError(violations)
    _rewrite(session, plan, proposal)
    record_event(
        session,
        kind="plan.assignment_changed",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload={"card_id": card_id, **_trace(snapshot, proposal, violations)},
    )


def change_machine(
    session: Session,
    plan: Plan,
    machine_id: int,
    worker_code: str,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str = "fr",
) -> None:
    """La propriétaire donne une machine à une autre dans le plan proposé (ADR 0060). L'habitude
    notée à l'écran « Machines » ne change pas."""
    if plan.status is not PlanStatus.PROPOSED:
        raise ValueError("plan is not pending")
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    board = Board(snapshot, plan_as_proposal(plan))
    if not board.use_machine(machine_id, worker_code):
        raise ValueError("machine cannot change hands")
    proposal = board.proposal(locale)
    violations = verify(snapshot, proposal)
    if violations:
        raise PlanRefusedError(violations)
    _rewrite(session, plan, proposal)
    record_event(
        session,
        kind="plan.machine_changed",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload={
            "machine_id": machine_id,
            "worker": worker_code,
            **_trace(snapshot, proposal, violations),
        },
    )


def fill_plan(
    session: Session, plan: Plan, *, at: datetime, min_batches: int, actor: str, locale: str = "fr"
) -> None:
    """« Tout répartir » : le code donne ce qui reste sans ouvrière, sans déplacer le reste."""
    if plan.status is not PlanStatus.PROPOSED:
        raise ValueError("plan is not pending")
    planning = prepare_planning(session, at=at, min_batches=min_batches, actor=actor)
    board = Board(planning.snapshot, plan_as_proposal(plan))
    fill(board, parse_rules(planning.rules_text), wishes_of(session, plan))
    proposal = board.proposal(locale)
    violations = verify(planning.snapshot, proposal)
    if violations:
        raise PlanRefusedError(violations)
    _rewrite(session, plan, proposal)
    record_event(
        session,
        kind="plan.filled",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload=_trace(planning.snapshot, proposal, violations),
    )


def reopen_plan(
    session: Session, *, at: datetime, min_batches: int, actor: str, locale: str = "fr"
) -> Plan:
    """« Changer le plan » : une copie du plan suivi, à modifier puis à valider. Il reste suivi en
    attendant. Les cartes finies en sortent, les nouvelles et celles qui ne sont plus possibles
    (ouvrière partie, blocage) arrivent sans ouvrière. Un plan déjà à valider est mis à jour."""
    if (pending := pending_plan(session)) is not None:
        snapshot = build_snapshot(session, at, min_batches=min_batches)
        proposal = Board(snapshot, plan_as_proposal(pending)).proposal(locale)
        if violations := verify(snapshot, proposal):
            raise PlanRefusedError(violations)
        _rewrite(session, pending, proposal)
        record_event(
            session,
            kind="plan.refreshed",
            entity="plan",
            entity_id=pending.id,
            actor=actor,
            payload=_trace(snapshot, proposal, violations),
        )
        return pending
    return copy_followed_plan(session, at=at, min_batches=min_batches, actor=actor, locale=locale)


def copy_followed_plan(
    session: Session, *, at: datetime, min_batches: int, actor: str, locale: str = "fr"
) -> Plan:
    """Le plan suivi, proposé de nouveau sans ce qui n'est plus possible : rien n'est redonné."""
    current = current_plan(session)
    if current is None:
        raise LookupError("no followed plan")
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    proposal = Board(snapshot, plan_as_proposal(current)).proposal(locale)
    return manual_plan(session, proposal, at=at, min_batches=min_batches, actor=actor)


def validate_plan(
    session: Session, plan: Plan, *, at: datetime, min_batches: int, actor: str
) -> None:
    """Validation par la propriétaire, après une dernière vérification sur l'état actuel."""
    if plan.status is not PlanStatus.PROPOSED:
        raise ValueError("plan is not pending")
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    proposal = plan_as_proposal(plan)
    # Une machine notée, retirée ou en panne depuis : les autres restent où elles sont.
    fitted = with_machines(snapshot, proposal)
    if violations := verify(snapshot, fitted):
        raise PlanRefusedError(violations)
    if fitted.machines != proposal.machines:
        _rewrite(session, plan, fitted)
    proposal = fitted
    for previous in session.query(Plan).filter_by(status=PlanStatus.VALIDATED):
        previous.status = PlanStatus.SUPERSEDED
    session.flush()
    plan.status = PlanStatus.VALIDATED
    session.flush()
    record_event(
        session,
        kind="plan.validated",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload=_trace(snapshot, proposal, violations),
    )


def restore_plan(
    session: Session, plan: Plan, *, at: datetime, min_batches: int, actor: str
) -> bool:
    """Remet en service un plan déjà validé, quand le lot qui l'a remplacé est annulé (ADR 0039).
    Faux, et rien ne change : il ne passe plus la vérification."""
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    proposal = with_machines(snapshot, plan_as_proposal(plan))
    if violations := verify(snapshot, proposal):
        return False
    for current in session.query(Plan).filter_by(status=PlanStatus.VALIDATED):
        current.status = PlanStatus.SUPERSEDED
    session.flush()
    plan.status = PlanStatus.VALIDATED
    session.flush()
    record_event(
        session,
        kind="plan.restored",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload=_trace(snapshot, proposal, violations),
    )
    return True


def machine_user(session: Session, plan: Plan | None, machine: Machine) -> Worker | None:
    """Celle qui a cette machine dans le plan ; s'il n'en dit rien, celle de l'habitude, sauf si
    le plan lui a donné une autre machine pour ce travail."""
    uses = plan.machines if plan is not None else []
    if (use := next((u for u in uses if u.machine_id == machine.id), None)) is not None:
        return use.worker
    usual = machine.worker
    if usual is None or any(
        u.worker_id == usual.id and u.machine.operation_id == machine.operation_id for u in uses
    ):
        return None
    return usual


def release_cards(
    session: Session, machine: Machine, *, at: datetime, min_batches: int, actor: str, locale: str
) -> list[int]:
    """Panne d'une machine (ADR 0056 et 0060) : les cartes prévues dessus et pas commencées, et la
    suite de leurs lots, n'ont plus d'ouvrière. Le plan suivi est remplacé par un autre, pour
    garder l'ancien intact ; il n'est pas vérifié, car des cartes attendent d'être redonnées. Rend
    les cartes retirées."""
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    running = {w.current_card_id for w in snapshot.workers}
    pending, followed = pending_plan(session), current_plan(session)

    def planned_on(plan: Plan) -> list[int]:
        user = machine_user(session, plan, machine)
        return [
            a.card_id
            for a in plan.assignments
            if user is not None
            and a.worker_id == user.id
            and a.card.operation_id == machine.operation_id
        ]

    def without_her(plan: Plan) -> tuple[Board, set[int]]:
        proposal = plan_as_proposal(plan)
        board = Board(
            snapshot, PlanProposal(assignments=proposal.assignments, machines=proposal.machines)
        )
        hers = planned_on(plan)
        gone: set[int] = set()
        for card_id in hers:
            if card_id in board.cards and card_id not in running:
                gone |= {card_id, *board.later(board.cards[card_id])} - running
                board.put_aside(card_id)
        return board, gone

    if pending is not None:
        board, gone = without_her(pending)
        if gone:
            proposal = board.proposal(locale).model_copy(update={"alerts": list(pending.alerts)})
            if violations := verify(snapshot, proposal):
                invalidate_plan(session, pending, violations, actor=actor)
            else:
                _rewrite(session, pending, proposal)
    if followed is None:
        return []
    _, gone = without_her(followed)
    if not gone:
        return []
    hers, user = set(planned_on(followed)), machine_user(session, followed, machine)
    assert user is not None  # sans elle, aucune carte ne sort
    reasons = {
        card_id: translate(locale, f"plan.reason.{'machine' if card_id in hers else 'waiting'}")
        for card_id in sorted(gone)
    }
    _replace_followed(
        session,
        followed,
        gone,
        unassigned=[UnassignedCard(card_id=i, reason=r) for i, r in reasons.items()],
        machines=[u for u in followed.machines if u.machine_id != machine.id],
        kind="plan.released",
        trace={"worker": user.code},
        actor=actor,
    )
    return sorted(gone)


def release_worker(
    session: Session, worker: Worker, *, at: datetime, min_batches: int, actor: str, locale: str
) -> None:
    """Ouvrière retirée (ADR 0068) : ses cartes pas finies et la suite de leurs lots n'ont plus
    d'ouvrière, dans le plan suivi et dans le plan à valider. Comme pour une panne, le plan suivi
    est remplacé par un autre, qui n'est pas vérifié : ses cartes attendent d'être redonnées."""
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    board = Board(snapshot, PlanProposal(assignments=[]))

    def hers(plan: Plan) -> set[int]:
        mine = (a.card_id for a in plan.assignments if a.worker_id == worker.id)
        return {card_id for card_id in mine if card_id in board.cards}

    def concerns(plan: Plan | None) -> bool:
        return plan is not None and (
            bool(hers(plan)) or any(use.worker_id == worker.id for use in plan.machines)
        )

    pending, followed = pending_plan(session), current_plan(session)
    if pending is not None and concerns(pending):
        proposal = Board(snapshot, plan_as_proposal(pending)).proposal(locale)
        if violations := verify(snapshot, proposal):
            invalidate_plan(session, pending, violations, actor=actor)
        else:
            _rewrite(session, pending, proposal)
    if followed is None or not concerns(followed):
        return
    running = {w.current_card_id for w in snapshot.workers}
    left = hers(followed)
    given = {a.card_id for a in followed.assignments}
    after = {later for card_id in left for later in board.later(board.cards[card_id])}
    gone = left | ((after & given) - running)
    _replace_followed(
        session,
        followed,
        gone,
        unassigned=[
            UnassignedCard(
                card_id=card_id,
                reason=translate(locale, f"plan.reason.{'left' if card_id in left else 'waiting'}"),
            )
            for card_id in sorted(gone)
        ],
        machines=[use for use in followed.machines if use.worker_id != worker.id],
        kind="plan.released",
        trace={"worker": worker.code},
        actor=actor,
    )


def withdraw_cards(
    session: Session,
    card_ids: set[int],
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str = "fr",
) -> None:
    """Travail qui n'existe plus (commande annulée ou corrigée, ADR 0067) : il sort du plan suivi et
    du plan à valider. Le reste ne bouge pas, et rien n'est redonné."""

    def mentions(plan: Plan | None) -> bool:
        return plan is not None and not card_ids.isdisjoint(
            {a.card_id for a in plan.assignments} | {u["card_id"] for u in plan.unassigned}
        )

    pending, followed = pending_plan(session), current_plan(session)
    if pending is not None and mentions(pending):
        snapshot = build_snapshot(session, at, min_batches=min_batches)
        old = plan_as_proposal(pending)
        rest = [a for a in old.assignments if a.card_id not in card_ids]
        board = Board(snapshot, old.model_copy(update={"assignments": rest}))
        proposal = board.proposal(locale)
        if violations := verify(snapshot, proposal):
            invalidate_plan(session, pending, violations, actor=actor)
        else:
            _rewrite(session, pending, proposal)
    if followed is not None and mentions(followed):
        _replace_followed(
            session,
            followed,
            card_ids,
            unassigned=[],
            machines=list(followed.machines),
            kind="plan.withdrawn",
            actor=actor,
        )


def _replace_followed(
    session: Session,
    followed: Plan,
    gone: set[int],
    *,
    unassigned: list[UnassignedCard],
    machines: list[PlanMachine],
    kind: str,
    actor: str,
    trace: dict[str, Any] | None = None,
) -> None:
    """Le plan suivi sans les cartes `gone`, dans un nouveau plan : l'ancien reste intact."""
    kept = [a for a in followed.assignments if a.card_id not in gone]
    followed.status = PlanStatus.SUPERSEDED
    session.flush()
    plan = Plan(
        status=PlanStatus.VALIDATED,
        source=followed.source,
        decision_event_id=followed.decision_event_id,
        alerts=list(followed.alerts),
        unassigned=[
            *(u for u in followed.unassigned if u["card_id"] not in gone),
            *(u.model_dump(mode="json") for u in unassigned),
        ],
        assignments=[
            Assignment(card_id=a.card_id, worker_id=a.worker_id, position=a.position) for a in kept
        ],
        machines=[PlanMachine(machine_id=u.machine_id, worker_id=u.worker_id) for u in machines],
    )
    session.add(plan)
    session.flush()
    record_event(
        session,
        kind=kind,
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload={"previous_plan_id": followed.id, **(trace or {}), "card_ids": sorted(gone)},
    )


def invalidate_plan(
    session: Session, plan: Plan, violations: list[Violation], *, actor: str
) -> None:
    """Le plan proposé ne passe plus la vérification (l'atelier a bougé) : il n'est plus affiché."""
    if plan.status is not PlanStatus.PROPOSED:
        return
    plan.status = PlanStatus.REJECTED
    session.flush()
    record_event(
        session,
        kind="plan.invalidated",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload={"violations": [v.model_dump(mode="json") for v in violations]},
    )


def reject_plan(session: Session, plan: Plan, *, actor: str, wish: Wishes | None = None) -> None:
    """`wish` : ce qui n'allait pas, tracé avec le refus."""
    if plan.status is not PlanStatus.PROPOSED:
        raise ValueError("plan is not pending")
    plan.status = PlanStatus.REJECTED
    session.flush()
    record_event(
        session,
        kind="plan.rejected",
        entity="plan",
        entity_id=plan.id,
        actor=actor,
        payload={"wish": wish.model_dump(mode="json")} if wish is not None else {},
    )


def wishes_of(session: Session, plan: Plan) -> Wishes:
    """Demandes dont ce plan tient compte ; aucune pour un plan fait à la main ou par l'agent."""
    if plan.decision_event_id is None:
        return NO_WISH
    payload: dict[str, Any] = session.get_one(Event, plan.decision_event_id).payload
    return Wishes.model_validate(payload.get("wishes", {}))


def was_edited(session: Session, plan: Plan) -> bool:
    """La propriétaire a déplacé des travaux ou des machines dans ce plan : un nouveau plan ne les
    garde pas."""
    moves = session.query(Event).filter(
        Event.kind.in_(["plan.assignment_changed", "plan.machine_changed"]),
        Event.entity == "plan",
        Event.entity_id == plan.id,
    )
    return moves.first() is not None


def unknown_in(wish: Wishes, snapshot: Snapshot) -> tuple[list[int], list[str]]:
    """Commandes sans travail à planifier et ouvrières absentes ou inconnues de la demande."""
    orders = {c.order_id for c in snapshot.cards}
    present = {w.code for w in snapshot.workers if w.present}
    return (
        [order_id for order_id in wish.first_orders if order_id not in orders],
        [code for code in wish.spared_workers if code not in present],
    )


def refuse_and_replan(
    session: Session,
    plan: Plan,
    wish: Wishes,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str = "fr",
) -> Decision:
    """Refuse le plan et en refait un avec ce que la propriétaire demande (ADR 0050), en plus de
    ses demandes précédentes. `ValueError` : commande ou ouvrière qui n'est pas dans l'atelier."""
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    if wish == NO_WISH or any(unknown_in(wish, snapshot)):
        raise ValueError("unknown wish")
    wishes = wishes_of(session, plan).then(wish)
    reject_plan(session, plan, actor=actor, wish=wish)
    return plan_by_code(
        session, at=at, min_batches=min_batches, actor=actor, locale=locale, wishes=wishes
    )


def already_refused(session: Session, plan: Plan) -> bool:
    """Vrai si la propriétaire a déjà refusé ce même plan depuis le dernier plan validé : mêmes
    cartes, aux mêmes ouvrières, dans le même ordre."""

    def content(p: Plan) -> tuple[set[tuple[int, int, int]], set[int]]:
        given = {(a.card_id, a.worker_id, a.position) for a in p.assignments}
        return given, {u["card_id"] for u in p.unassigned}

    followed = current_plan(session)
    refused = (
        session.query(Plan)
        .join(Event, (Event.entity_id == Plan.id) & (Event.entity == "plan"))
        .filter(
            Event.kind == "plan.rejected",
            Plan.id < plan.id,
            Plan.id > (followed.id if followed else 0),
        )
    )
    return any(content(p) == content(plan) for p in refused)


@dataclass(frozen=True)
class Change:
    card_id: int
    before: str | None
    after: str | None


def plan_changes(before: Plan | None, after: Plan) -> list[Change]:
    """Ce qui change entre le plan suivi et le plan proposé (par carte, code d'ouvrière)."""
    old = {a.card_id: a.worker.code for a in before.assignments} if before else {}
    new = {a.card_id: a.worker.code for a in after.assignments}
    return [
        Change(card_id=c, before=old.get(c), after=new.get(c))
        for c in sorted(old.keys() | new.keys())
        if old.get(c) != new.get(c)
    ]
