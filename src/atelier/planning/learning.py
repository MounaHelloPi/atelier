"""Écarts entre le plan proposé et le plan validé par la propriétaire (ADR 0035).

Calculé par le code à partir du journal seul. Le rapport décrit des cartes et des
opérations, jamais une ouvrière : ni code, ni prénom, ni total par personne (ADR 0024).
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session

from atelier.models import Event, Plan, Worker
from atelier.names import contains_worker_name
from atelier.planning.schemas import PlanProposal, Snapshot

REASON_MAX_LENGTH = 200


class ReasonNamesWorkerError(ValueError):
    """Le motif désigne une ouvrière, par son prénom (ADR 0022) ou par son code : rien n'est
    enregistré. Un motif décrit la carte ou l'atelier, jamais une personne (ADR 0035)."""


def _names_a_code(session: Session, text: str) -> bool:
    words = set(re.findall(r"[^\W_]+", text.casefold()))
    return any(code.casefold() in words for (code,) in session.query(Worker.code))


def clean_reason(session: Session, reason: str | None) -> str | None:
    """Motif facultatif d'un changement d'affectation : court, sans prénom."""
    text = " ".join((reason or "").split())
    if not text:
        return None
    if len(text) > REASON_MAX_LENGTH:
        raise ValueError("reason too long")
    if contains_worker_name(session, text) or _names_a_code(session, text):
        raise ReasonNamesWorkerError("reason names a worker")
    return text


class Outcome(StrEnum):
    """Ce qu'est devenue une décision de l'agent."""

    VALIDATED_AS_IS = "validated_as_is"
    VALIDATED_CHANGED = "validated_changed"
    REJECTED = "rejected"
    INVALIDATED = "invalidated"
    NO_DECISION = "no_decision"  # remplacé par un autre plan, ou encore en attente
    REFUSED_BY_CHECK = "refused_by_check"
    OUTAGE = "outage"


class ChangeKind(StrEnum):
    OTHER_WORKER = "other_worker"  # carte donnée à une autre ouvrière
    NEW_RANK = "new_rank"  # même ouvrière, autre place dans la file
    PLACED = "placed"  # carte laissée sans ouvrière, placée par la propriétaire


def classify_change(before: PlanProposal, after: PlanProposal, card_id: int) -> ChangeKind | None:
    old = next((a for a in before.assignments if a.card_id == card_id), None)
    new = next((a for a in after.assignments if a.card_id == card_id), None)
    if new is None:
        return None
    if old is None:
        return ChangeKind.PLACED
    if old.worker_code != new.worker_code:
        return ChangeKind.OTHER_WORKER
    if old.position != new.position:
        return ChangeKind.NEW_RANK
    return None


@dataclass(frozen=True)
class ChangeLine:
    """Un changement de la propriétaire : la carte (genre, opération), jamais l'ouvrière."""

    kind: ChangeKind
    card_kind: str  # "batch", "cutting" ou "rework"
    operation: str | None
    reason: str | None


@dataclass(frozen=True)
class Example:
    """Un changement de la propriétaire, pour l'agent qui propose une règle (ADR 0036) :
    situation, plan proposé et plan changé, codes d'ouvrières remplacés par OUV01, OUV02…
    renumérotés à chaque exemple. Aucun lien d'un exemple à l'autre, donc aucun profil."""

    kind: ChangeKind
    card_id: int
    reason: str | None
    situation: Snapshot
    proposed: PlanProposal
    changed: PlanProposal


def _swap_codes(text: str, codes: dict[str, str]) -> str:
    if not codes:
        return text
    pattern = r"(?<![^\W_])(" + "|".join(map(re.escape, codes)) + r")(?![^\W_])"
    return re.sub(pattern, lambda m: codes[m[1]], text)


def pseudonymize(
    snapshot: Snapshot, *proposals: PlanProposal
) -> tuple[Snapshot, list[PlanProposal]]:
    """Codes remplacés par OUV01, OUV02… dans l'ordre de la photo, textes libres compris. Pas
    C01 : ce sont les codes de la semaine de démo, un pseudonyme passerait pour une vraie."""
    codes = {w.code: f"OUV{i:02d}" for i, w in enumerate(snapshot.workers, start=1)}
    for proposal in proposals:  # code inconnu de la photo : jamais vu, mais jamais recopié
        for a in proposal.assignments:
            codes.setdefault(a.worker_code, f"OUV{len(codes) + 1:02d}")

    def swap(value: Any) -> Any:
        if isinstance(value, str):
            return _swap_codes(value, codes)
        if isinstance(value, list):
            return [swap(v) for v in value]
        if isinstance(value, dict):
            return {k: swap(v) for k, v in value.items()}
        return value

    situation = Snapshot.model_validate(swap(snapshot.model_dump(mode="json")))
    return situation, [
        PlanProposal.model_validate(swap(p.model_dump(mode="json"))) for p in proposals
    ]


@dataclass
class WeekReport:
    start: date
    outcomes: Counter[Outcome] = field(default_factory=Counter)
    violations: Counter[str] = field(default_factory=Counter)
    changes: list[ChangeLine] = field(default_factory=list)
    # Pour l'agent seulement (ADR 0036), jamais dans le rapport Markdown.
    examples: list[Example] = field(default_factory=list, repr=False)

    @property
    def end(self) -> date:
        return self.start + timedelta(days=6)

    def by_kind(self) -> dict[ChangeKind, list[ChangeLine]]:
        grouped: dict[ChangeKind, list[ChangeLine]] = {}
        for line in self.changes:
            grouped.setdefault(line.kind, []).append(line)
        return grouped


def _events(session: Session, kind: str, plan_id: int) -> list[Event]:
    return (
        session.query(Event)
        .filter_by(kind=kind, entity="plan", entity_id=plan_id)
        .order_by(Event.id)
        .all()
    )


def _changes(
    snapshot: Snapshot, proposal: PlanProposal, events: list[Event]
) -> list[tuple[ChangeLine, Example]]:
    cards = {c.id: c for c in snapshot.cards}
    found: list[tuple[ChangeLine, Example]] = []
    before = proposal
    for event in events:
        payload: dict[str, Any] = event.payload
        after = PlanProposal.model_validate(payload["proposal"])
        card_id = payload["card_id"]
        kind = classify_change(before, after, card_id)
        card = cards.get(card_id)
        if kind is not None and card is not None:
            reason = payload.get("reason")
            situation, (old, new) = pseudonymize(snapshot, before, after)
            found.append(
                (
                    ChangeLine(kind, card.kind, card.operation, reason),
                    Example(kind, card_id, reason, situation, old, new),
                )
            )
        before = after
    return found


def weekly_report(session: Session, week_start: date) -> WeekReport:
    """Décisions de l'agent tracées du lundi `week_start` au dimanche (heures du journal, UTC)."""
    report = WeekReport(start=week_start)
    start = datetime.combine(week_start, time())
    decisions = (
        session.query(Event)
        .filter(
            Event.kind == "plan.decision",
            Event.at >= start,
            Event.at < start + timedelta(days=7),
        )
        .order_by(Event.id)
    )
    for decision in decisions:
        payload: dict[str, Any] = decision.payload
        if payload.get("error"):
            report.outcomes[Outcome.OUTAGE] += 1
            continue
        if not payload.get("accepted"):
            report.outcomes[Outcome.REFUSED_BY_CHECK] += 1
            report.violations.update({v["code"] for v in payload.get("violations", [])})
            continue
        plan = session.query(Plan).filter_by(decision_event_id=decision.id).one_or_none()
        if plan is None:
            report.outcomes[Outcome.NO_DECISION] += 1
            continue
        changes = _changes(
            Snapshot.model_validate(payload["snapshot"]),
            PlanProposal.model_validate(payload["proposal"]),
            _events(session, "plan.assignment_changed", plan.id),
        )
        report.changes.extend(line for line, _ in changes)
        report.examples.extend(example for _, example in changes)
        if _events(session, "plan.validated", plan.id):
            outcome = Outcome.VALIDATED_CHANGED if changes else Outcome.VALIDATED_AS_IS
        elif _events(session, "plan.rejected", plan.id):
            outcome = Outcome.REJECTED
        elif _events(session, "plan.invalidated", plan.id):
            outcome = Outcome.INVALIDATED
        else:
            outcome = Outcome.NO_DECISION
        report.outcomes[outcome] += 1
    return report
