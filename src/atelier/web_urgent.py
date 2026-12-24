"""« Urgence » depuis l'accueil : choisir la commande, puis valider le plan déjà préparé.

Mêmes fonctions que les écrans Commandes et Plan, donc mêmes contrôles et même trace.
"""

from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.config import Settings
from atelier.day import URLS, build_day
from atelier.models import CLOSED_ORDERS, OrderStatus, ProductionOrder
from atelier.orders import set_urgent
from atelier.picks import put_urgent_first
from atelier.planning.service import plan_by_code
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER

# Un brouillon se lance d'abord ; une commande finie ou annulée n'a plus rien d'urgent.
NOT_RUNNING = (OrderStatus.DRAFT, *CLOSED_ORDERS)


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    min_batches = settings.median_min_batches

    @app.get("/journee/urgence", response_class=HTMLResponse)
    def choose_urgent(request: Request) -> Response:
        with factory() as session:
            orders = (
                session.query(ProductionOrder)
                .filter(ProductionOrder.status.not_in(NOT_RUNNING))
                .order_by(ProductionOrder.due_date, ProductionOrder.id)
                .all()
            )
            return templates.TemplateResponse(request, "day_urgent.html", {"orders": orders})

    @app.post("/journee/urgence")
    async def post_urgent_order(request: Request) -> Response:
        choice = field(await read_form(request), "order_id")
        with factory() as session:
            order = session.get(ProductionOrder, int(choice)) if choice.isdecimal() else None
            if order is None or order.status in NOT_RUNNING:
                raise HTTPException(404)
            set_urgent(session, order, True, actor=OWNER)
            put_urgent_first(session, workshop_day(clock()), order.id, actor=OWNER)
            # Enregistrée à part : l'urgence reste notée même si aucun plan n'est possible.
            session.commit()
            answer: dict[str, object] = {"urgente": order.id}
            now = clock()
            day = build_day(session, now, min_batches=min_batches)
            if day.anyone_present and day.open_cards:
                try:
                    decision = plan_by_code(
                        session,
                        at=now,
                        min_batches=min_batches,
                        actor=OWNER,
                        locale=settings.locale,
                    )
                    session.commit()
                    if decision.error:
                        answer["erreur"] = decision.error
                    elif decision.plan is None:
                        answer["refus"] = decision.event_id
                    else:
                        answer["propose"] = decision.plan.id
                except IntegrityError:
                    session.rollback()
                    answer["erreur"] = "concurrent"
        return RedirectResponse(f"{URLS['plan']}?{urlencode(answer)}", status_code=303)
