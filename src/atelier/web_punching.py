"""Écrans du pointage (tâches 1.4 et 2.2) : liste des ouvrières (propriétaire) et poste de pointage.

Le prénom s'affiche seulement sur le poste local, jamais dans le journal.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.clock import to_local
from atelier.models import Card, PunchKind, Worker
from atelier.punching import (
    PunchRefusedError,
    UnknownWorkerError,
    card_duration_seconds,
    create_worker,
    find_worker,
    punch,
)
from atelier.web_forms import field as _one
from atelier.web_forms import read_form as _form
from atelier.web_orders import OWNER

ACTIONS: dict[str, PunchKind] = {
    "arrival": PunchKind.ARRIVAL,
    "departure": PunchKind.DEPARTURE,
    "exit": PunchKind.EXIT,
    "return": PunchKind.RETURN,
    "card_start": PunchKind.CARD_START,
    "card_end": PunchKind.CARD_END,
}


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["punch_action_key"] = lambda action: f"punch.{action}"

    def render(request: Request, name: str, ctx: dict[str, Any], status: int = 200) -> Response:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    # Ouvrières (propriétaire) ---------------------------------------------
    def workers_page(request: Request, session: Session, error: str | None = None) -> Response:
        workers = session.query(Worker).order_by(Worker.code).all()
        return render(
            request, "workers.html", {"workers": workers, "error": error}, 422 if error else 200
        )

    @app.get("/ouvrieres", response_class=HTMLResponse)
    def list_workers(request: Request) -> Response:
        with factory() as session:
            return workers_page(request, session)

    @app.post("/ouvrieres")
    async def add_worker(request: Request) -> Response:
        form = await _form(request)
        with factory() as session:
            try:
                create_worker(session, _one(form, "code"), _one(form, "first_name"), actor=OWNER)
                session.commit()
            except (ValueError, IntegrityError):
                session.rollback()
                return workers_page(request, session, "workers.error")
        return RedirectResponse("/ouvrieres", status_code=303)

    # Poste de pointage -----------------------------------------------------
    def punch_page(
        request: Request,
        message: tuple[str, dict[str, object]] | None = None,
        error: str | None = None,
    ) -> Response:
        ctx = {"actions": list(ACTIONS), "message": message, "error": error}
        return render(request, "punch.html", ctx, 422 if error else 200)

    @app.get("/pointage", response_class=HTMLResponse)
    def show_punch(request: Request) -> Response:
        return punch_page(request)

    @app.post("/pointage")
    async def post_punch(request: Request) -> Response:
        form = await _form(request)
        kind = ACTIONS.get(_one(form, "action"))
        if kind is None:
            return punch_page(request, error="punch.error.kind")
        card_text = _one(form, "card")
        card_id: int | None = None
        if kind in {PunchKind.CARD_START, PunchKind.CARD_END}:
            if not card_text.isdigit():
                return punch_page(request, error="punch.error.unknown_card")
            card_id = int(card_text)
        at = clock()
        with factory() as session:
            try:
                worker = find_worker(session, _one(form, "code"))
                recorded = punch(session, worker.code, kind, at=at, card_id=card_id)
            except UnknownWorkerError:
                return punch_page(request, error="punch.error.unknown_worker")
            except PunchRefusedError as err:
                session.rollback()
                return punch_page(request, error=err.key)
            params: dict[str, object] = {
                "name": worker.first_name,
                "time": to_local(at).strftime("%H:%M"),
                "card": card_id,
            }
            if kind is PunchKind.CARD_END and card_id is not None:
                card = session.get(Card, card_id)
                if card is not None:
                    params["minutes"] = round(card_duration_seconds(session, card) / 60)
            key = f"punch.ok.{kind.value}"
            if kind is PunchKind.DEPARTURE and recorded.card_id is not None:
                key, params["card"] = "punch.ok.departure_paused", recorded.card_id
            if kind is PunchKind.EXIT and recorded.card_id is not None:
                key, params["card"] = "punch.ok.exit_paused", recorded.card_id
            if kind is PunchKind.RETURN and recorded.card_id is not None:
                key, params["card"] = "punch.ok.return_resumed", recorded.card_id
            session.commit()
        return punch_page(request, message=(key, params))
