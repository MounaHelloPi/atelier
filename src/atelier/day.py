"""Démarche guidée « Préparer ma journée » (tâche 3.10, ADR 0031) : où en est la journée.

L'avancement n'est pas enregistré, il se lit dans les données de l'atelier : on peut donc
s'arrêter, passer par un autre écran ou par le chat, puis reprendre au bon endroit. Seule la
réponse « aucun souci aujourd'hui » n'existe nulle part ailleurs : elle est notée au journal.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.events import record_event
from atelier.machines import machines
from atelier.models import (
    CLOSED_ORDERS,
    Blockage,
    Event,
    Incident,
    Operation,
    OrderStatus,
    Plan,
    ProductionOrder,
    Skill,
    Worker,
)
from atelier.orders import create_operation
from atelier.planning.schemas import PlanProposal, Snapshot
from atelier.planning.service import build_snapshot, current_plan, pending_plan, plan_as_proposal
from atelier.planning.verifier import verify

NO_ISSUE = "day.no_issue"
URLS = {
    "team": "/journee/equipe",
    "orders": "/journee/commandes",
    "issues": "/journee/soucis",
    "plan": "/journee/plan",
}
# Raisons de refaire le plan suivi. L'ordre choisi par une ouvrière au pointage n'en est pas une.
_OUTDATED = {"absent", "skill", "blocked", "forgotten"}
_CODE_LENGTH = 8


@dataclass(frozen=True)
class DayStep:
    key: str  # day.step.<key>
    done: bool

    @property
    def url(self) -> str:
        return URLS[self.key]


@dataclass(frozen=True)
class Day:
    steps: list[DayStep]
    anyone_present: bool
    open_cards: int
    plan_outdated: bool  # un plan existe, suivi ou à valider, mais l'atelier a changé depuis

    @property
    def next_step(self) -> DayStep | None:
        return next((step for step in self.steps if not step.done), None)


def _holds(plan: Plan, snapshot: Snapshot) -> bool:
    """Le plan, sans ses cartes finies, passe encore la vérification du code : personne d'affecté
    n'est absent et aucune carte faisable n'est oubliée."""
    still_open = {card.id for card in snapshot.cards}
    proposal = plan_as_proposal(plan)
    rest = PlanProposal(
        assignments=[a for a in proposal.assignments if a.card_id in still_open],
        unassigned=[u for u in proposal.unassigned if u.card_id in still_open],
    )
    return not any(v.code in _OUTDATED for v in verify(snapshot, rest))


def plan_still_holds(session: Session, snapshot: Snapshot) -> bool:
    """Un plan est suivi, il tient encore et aucun autre n'attend."""
    plan = current_plan(session)
    return plan is not None and pending_plan(session) is None and _holds(plan, snapshot)


def _issues_answered(session: Session, at: datetime) -> bool:
    today = workshop_day(at)
    said_none = (
        session.query(Event)
        .filter_by(kind=NO_ISSUE, entity="day", entity_id=today.toordinal())
        .first()
    )
    if said_none is not None or session.query(Incident).filter_by(day=today).first() is not None:
        return True
    if any(m.down_since and workshop_day(m.down_since) == today for m in machines(session)):
        return True
    last = session.query(Blockage).order_by(Blockage.opened_at.desc()).first()
    return last is not None and workshop_day(last.opened_at) == today


def record_no_issue(session: Session, at: datetime, *, actor: str) -> None:
    if not _issues_answered(session, at):
        day = workshop_day(at).toordinal()
        record_event(session, kind=NO_ISSUE, entity="day", entity_id=day, actor=actor)
        session.flush()


def build_day(session: Session, at: datetime, *, min_batches: int) -> Day:
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    present = any(w.present for w in snapshot.workers)
    running = session.query(ProductionOrder).filter(
        ProductionOrder.status.not_in([OrderStatus.DRAFT, *CLOSED_ORDERS])
    )
    plan = pending_plan(session) or current_plan(session)
    return Day(
        steps=[
            DayStep("team", present),
            DayStep("orders", running.first() is not None),
            DayStep("issues", _issues_answered(session, at)),
            DayStep("plan", plan_still_holds(session, snapshot)),
        ],
        anyone_present=present,
        open_cards=len(snapshot.cards),
        plan_outdated=plan is not None
        and present
        and bool(snapshot.cards)
        and not _holds(plan, snapshot),
    )


def unknown_work(session: Session) -> list[str]:
    """Opérations des ordres en cours ou à lancer que personne dans l'atelier ne connaît."""
    orders = session.query(ProductionOrder).filter(ProductionOrder.status.not_in(CLOSED_ORDERS))
    needed = {step.operation_id for order in orders for step in order.steps}
    known = {
        skill.operation_id
        for skill in session.query(Skill)
        .join(Worker, Skill.worker_id == Worker.id)
        .filter(Worker.active.is_(True))
    }
    missing = session.query(Operation).filter(Operation.id.in_(needed - known))
    return [op.name for op in missing.order_by(Operation.name)]


def suggested_code(session: Session) -> str:
    taken = {code for (code,) in session.query(Worker.code)}
    return next(code for n in range(1, 1000) if (code := f"C{n:02d}") not in taken)


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


def ensure_operation(session: Session, name: str, *, actor: str) -> Operation:
    """Opération de ce nom, créée si besoin : la propriétaire n'a pas de code à inventer."""
    for op in session.query(Operation):
        if _plain(op.name) == _plain(name):
            return op
    base = re.sub(r"[^A-Z0-9]", "", _plain(name).upper())[:_CODE_LENGTH] or "OP"
    taken = {code for (code,) in session.query(Operation.code)}
    code, number = base, 2
    while code in taken:
        code, number = f"{base}{number}", number + 1
    return create_operation(session, code, name, actor=actor)
