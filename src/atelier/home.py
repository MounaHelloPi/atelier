"""Accueil de la propriétaire (tâche 3.7, ADR 0027) : l'atelier du jour, en lecture seule.

Trois réponses : ce qui attend une décision, qui est là, où en sont les commandes.
L'avancement est celui de la commande : aucun chiffre par ouvrière (ADR 0024).
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy.orm import Session

from atelier.board import BoardRow, build_board
from atelier.cutting import cutting_cards
from atelier.models import (
    CLOSED_ORDERS,
    PRODUCING,
    CardStatus,
    Incident,
    IncidentStatus,
    OrderStatus,
    ProductionOrder,
)
from atelier.planning.service import pending_plan
from atelier.rework import awaits_result, rework_cards
from atelier.shipments import defect_totals, good_pieces, pending_shipment, ready_to_ship


@dataclass(frozen=True)
class Decision:
    """Ce qui attend la propriétaire ; `kind` donne la phrase du catalogue."""

    kind: str  # home.decision.<kind>
    url: str
    params: dict[str, object]


@dataclass(frozen=True)
class OrderProgress:
    id: int
    article: str
    due_date: date
    urgent: bool
    ready: int
    total: int

    @property
    def percent(self) -> int:
        return min(100, self.ready * 100 // self.total) if self.total else 0


@dataclass(frozen=True)
class Home:
    decisions: list[Decision]
    team: list[BoardRow]
    orders: list[OrderProgress]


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
    progress = []
    for order in _open_orders(session):
        if order.status is not OrderStatus.DRAFT:
            progress.append(
                OrderProgress(
                    id=order.id,
                    article=order.article.name,
                    due_date=order.due_date,
                    urgent=order.urgent,
                    ready=sum(good_pieces(session, order).values()),
                    total=sum(line.quantity for line in order.lines),
                )
            )
    return Home(decisions=build_decisions(session), team=build_board(session, at), orders=progress)
