"""Où en est la journée : qui est là, ce qui reste à répartir, et si le plan tient encore.

Rien n'est enregistré : tout se lit dans les données de l'atelier.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import (
    CLOSED_ORDERS,
    Article,
    Operation,
    Plan,
    ProductionOrder,
    Skill,
    Worker,
)
from atelier.orders import create_operation
from atelier.planning.schemas import PlanProposal, Snapshot
from atelier.planning.service import build_snapshot, current_plan, pending_plan, plan_as_proposal
from atelier.planning.stations import with_machines
from atelier.planning.verifier import verify

# Raisons de refaire le plan suivi. L'ordre choisi par une ouvrière au pointage n'en est pas une.
_OUTDATED = {"absent", "skill", "machine", "blocked", "forgotten"}
_CODE_LENGTH = 8
MAX_NAME = 200  # d'un article ou d'une opération


@dataclass(frozen=True)
class Day:
    anyone_present: bool
    open_cards: int
    plan_ready: bool  # un plan est suivi, il tient encore et aucun autre n'attend
    plan_outdated: bool  # un plan existe, suivi ou à valider, mais l'atelier a changé depuis


def _holds(plan: Plan, snapshot: Snapshot) -> bool:
    """Le plan, sans ses cartes finies, passe encore la vérification du code : personne d'affecté
    n'est absent et aucune carte faisable n'est oubliée."""
    still_open = {card.id for card in snapshot.cards}
    proposal = plan_as_proposal(plan)
    rest = PlanProposal(
        assignments=[a for a in proposal.assignments if a.card_id in still_open],
        unassigned=[u for u in proposal.unassigned if u.card_id in still_open],
        machines=proposal.machines,
    )
    # Une machine notée ou retirée depuis ne périme le plan que s'il en manque une.
    rest = with_machines(snapshot, rest)
    return not any(v.code in _OUTDATED for v in verify(snapshot, rest))


def plan_still_holds(session: Session, snapshot: Snapshot) -> bool:
    """Un plan est suivi, il tient encore et aucun autre n'attend."""
    plan = current_plan(session)
    return plan is not None and pending_plan(session) is None and _holds(plan, snapshot)


def build_day(session: Session, at: datetime, *, min_batches: int) -> Day:
    snapshot = build_snapshot(session, at, min_batches=min_batches)
    present = any(w.present for w in snapshot.workers)
    plan = pending_plan(session) or current_plan(session)
    return Day(
        anyone_present=present,
        open_cards=len(snapshot.cards),
        plan_ready=plan_still_holds(session, snapshot),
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


def same_name(one: str, other: str) -> bool:
    """Même nom, sans compter les majuscules, les accents ni les espaces."""
    return _plain(one) == _plain(other)


def operation_named(
    session: Session, name: str, *, but: Operation | None = None
) -> Operation | None:
    return next(
        (op for op in session.query(Operation) if op is not but and same_name(op.name, name)), None
    )


def article_named(session: Session, name: str, *, but: Article | None = None) -> Article | None:
    return next(
        (a for a in session.query(Article) if a is not but and same_name(a.name, name)), None
    )


def rename_article(session: Session, article: Article, name: str, *, actor: str) -> None:
    """Les références déjà faites ne changent pas : la boutique les connaît. `KnownNameError` : un
    autre article s'appelle ainsi."""
    _rename(session, article, name, article_named(session, name, but=article), actor=actor)


def rename_operation(session: Session, operation: Operation, name: str, *, actor: str) -> None:
    """Le code interne ne change pas. `KnownNameError` : une autre opération s'appelle ainsi."""
    _rename(session, operation, name, operation_named(session, name, but=operation), actor=actor)


class KnownNameError(ValueError):
    """`name` : ce nom, tel qu'il est déjà écrit dans la liste."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.name = name


def _rename(
    session: Session,
    named: Article | Operation,
    name: str,
    known: Article | Operation | None,
    *,
    actor: str,
) -> None:
    if name.strip() == named.name:
        return  # même un nom en double d'avant le contrôle
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME:
        raise ValueError("invalid name")
    if known is not None:
        raise KnownNameError(known.name)
    before, named.name = named.name, name
    session.flush()
    record_event(
        session,
        kind=f"{named.__tablename__}.renamed",
        entity=named.__tablename__,
        entity_id=named.id,
        actor=actor,
        payload={"before": before, "after": name},
    )


def split_names(text: str) -> list[str]:
    """« Repassage, Boutons » : deux travaux."""
    return [name for part in re.split("[,;]", text) if (name := part.strip())]


def ensure_operation(session: Session, name: str, *, actor: str) -> Operation:
    """Opération de ce nom, créée si besoin : la propriétaire n'a pas de code à inventer."""
    if (known := operation_named(session, name)) is not None:
        return known
    base = re.sub(r"[^A-Z0-9]", "", _plain(name).upper())[:_CODE_LENGTH] or "OP"
    taken = {code for (code,) in session.query(Operation.code)}
    code, number = base, 2
    while code in taken:
        code, number = f"{base}{number}", number + 1
    return create_operation(session, code, name, actor=actor)
