"""Accueil de la propriétaire (tâche 3.7, ADR 0027) : l'atelier du jour, en lecture seule.

Deux réponses : ce qui attend une décision et qui est là. L'avancement des commandes est dans
« À faire » (`lots.py`).
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.board import BoardRow, build_board
from atelier.cutting import cutting_cards
from atelier.day import URLS
from atelier.machines import machines
from atelier.models import (
    CLOSED_ORDERS,
    PRODUCING,
    Article,
    CardStatus,
    Incident,
    IncidentStatus,
    Machine,
    OrderStatus,
    ProductionOrder,
    Worker,
)
from atelier.planning.service import pending_plan
from atelier.punching import exit_in_progress, is_present
from atelier.rework import awaits_result, rework_cards
from atelier.shipments import defect_totals, pending_shipment, ready_to_ship
from atelier.stoppages import build_troubles


@dataclass(frozen=True)
class Decision:
    """Ce qui attend la propriétaire ; `kind` donne la phrase du catalogue."""

    kind: str  # decision.what.<kind> et decision.act.<kind>
    url: str
    params: dict[str, object]


@dataclass(frozen=True)
class Home:
    decisions: list[Decision]
    team: list[BoardRow]


def order_decision(session: Session, order: ProductionOrder) -> Decision | None:
    url = f"/ordres/{order.id}"
    params: dict[str, object] = {"order": order.id, "article": order.article.name}
    if order.status is OrderStatus.DRAFT:
        return Decision("launch", url, params)
    if any(
        c.status is CardStatus.DONE and c.cut_quantity is None
        for c in cutting_cards(session, order)
    ):
        return Decision("cut", f"{url}/coupe", params)
    if pending_shipment(session, order) is not None:
        return Decision("resend", url, params)
    if order.status in PRODUCING:
        if any(awaits_result(c) for c in rework_cards(session, order)):
            return Decision("rework_result", url, params)
        if ready_to_ship(session, order):
            return Decision("ship", url, params)
        if any(total.waiting for total in defect_totals(session, order).values()):
            return Decision("rework", url, params)
    return None


def _open_orders(session: Session) -> list[ProductionOrder]:
    return (
        session.query(ProductionOrder)
        .filter(ProductionOrder.status.not_in(CLOSED_ORDERS))
        .order_by(ProductionOrder.urgent.desc(), ProductionOrder.due_date, ProductionOrder.id)
        .all()
    )


def build_decisions(session: Session) -> list[Decision]:
    """Ce qui attend la propriétaire : le même à l'accueil, dans « À faire » et dans le menu."""
    decisions: list[Decision] = []
    if pending_plan(session) is not None:
        decisions.append(Decision("plan", "/plan", {}))
    waiting = session.query(Incident).filter_by(status=IncidentStatus.READ).order_by(Incident.id)
    decisions += [
        Decision("incident", f"/imprevus/{i.id}", {"number": i.id}) for i in waiting if i.questions
    ]
    found = (order_decision(session, order) for order in _open_orders(session))
    return decisions + [decision for decision in found if decision is not None]


def build_home(session: Session, at: datetime) -> Home:
    return Home(decisions=build_decisions(session), team=build_board(session, at))


@dataclass(frozen=True)
class More:
    """Ce que chaque tuile de « Plus » dit de l'atelier, avant même d'être ouverte."""

    present: int
    workers: int
    stopped: int
    machines: int
    broken: int
    shipments: int


def build_more(session: Session, at: datetime) -> More:
    workers = session.query(Worker).filter_by(active=True).all()
    known = machines(session)
    return More(
        present=sum(
            is_present(session, w, at) and exit_in_progress(session, w, at) is None for w in workers
        ),
        workers=len(workers),
        stopped=len(build_troubles(session, at).rows),
        machines=len(known),
        broken=sum(m.down_since is not None for m in known),
        shipments=sum(d.kind in {"ship", "resend"} for d in build_decisions(session)),
    )


@dataclass(frozen=True)
class SetupStep:
    """Ce qu'un atelier neuf doit remplir une fois : titre `setup.<key>` au catalogue."""

    key: str
    url: str
    done: bool


def setup_steps(session: Session) -> list[SetupStep]:
    def any_of(model: type[Worker] | type[Machine] | type[Article]) -> bool:
        return session.query(model).first() is not None

    return [
        SetupStep("team", URLS["team"], any_of(Worker)),
        SetupStep("machines", "/machines", any_of(Machine)),
        SetupStep("articles", "/articles", any_of(Article)),
    ]
