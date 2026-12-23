"""Écran « Que fait-on aujourd'hui ? » (tâche 8.4, ADR 0042) : choisir commandes et lots.

Chaque geste est un formulaire : ajouter, monter, retirer. Le glisser-déposer (`atelier.js`)
remplit le même formulaire « placer » ; htmx évite seulement de recharger la page.
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.picks import NOT_PICKABLE, day_work, key_of, parse_ticket, place, put_back
from atelier.planning.service import current_plan, pending_plan
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER

CHOOSE = "/planifier"
PUT_BACK = "dehors"


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["lot_key"] = lambda order, lot: key_of(order.id, lot).text
    templates.env.globals["pickable"] = lambda lot: lot.state not in NOT_PICKABLE

    def page(
        request: Request, session: Session, opened: str | None, error: str | None = None
    ) -> Response:
        """`opened` : commande laissée ouverte sur ses lots après un geste."""
        ctx = {
            "work": day_work(session, workshop_day(clock())),
            "opened": opened,
            "pending": pending_plan(session) is not None,
            "followed": current_plan(session) is not None,
            "error": error,
        }
        status = 422 if error else 200
        return templates.TemplateResponse(request, "choose.html", ctx, status_code=status)

    @app.get(CHOOSE, response_class=HTMLResponse)
    def choose(request: Request, ouverte: str | None = None) -> Response:
        with factory() as session:
            return page(request, session, ouverte)

    @app.post(f"{CHOOSE}/placer")
    async def post_place(request: Request) -> Response:
        """`rang` vide : à la fin ; `vers` « dehors » : retirer du travail du jour."""
        form = await read_form(request)
        opened, rank = field(form, "ouverte"), field(form, "rang")
        day = workshop_day(clock())
        with factory() as session:
            try:
                ticket = parse_ticket(field(form, "ticket"))
                if field(form, "vers") == PUT_BACK:
                    put_back(session, day, ticket, actor=OWNER)
                else:
                    place(session, day, ticket, int(rank) if rank else None, actor=OWNER)
                session.commit()
            except (ValueError, LookupError, IntegrityError):
                # Lot fini ou refait entre-temps, ou deux gestes à la fois : l'écran est relu.
                session.rollback()
                return page(request, session, opened, "choose.error")
        query = f"?ouverte={int(opened)}" if opened.isdecimal() else ""
        return RedirectResponse(CHOOSE + query, status_code=303)
