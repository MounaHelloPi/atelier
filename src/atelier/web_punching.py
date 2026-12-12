"""Écrans du pointage (tâches 1.4, 2.2 et 3.8) : ouvrières (propriétaire) et poste de pointage.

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
from atelier.models import PunchKind, Worker
from atelier.punch_view import build_punch_view
from atelier.punching import (
    PunchRefusedError,
    UnknownWorkerError,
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
# Messages particuliers quand le pointage met un lot en pause ou le reprend.
_WITH_CARD = {
    PunchKind.DEPARTURE: "punch.ok.departure_paused",
    PunchKind.EXIT: "punch.ok.exit_paused",
    PunchKind.RETURN: "punch.ok.return_resumed",
}
# Après ces pointages, l'ouvrière a une suite à voir ; sinon l'écran revient au code.
_STAYS = frozenset({PunchKind.ARRIVAL, PunchKind.RETURN, PunchKind.CARD_END})
# Écran partagé : il revient seul à la saisie du code.
BACK_SECONDS = 30

Message = tuple[str, dict[str, object]]


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["punch_action_key"] = lambda action: f"punch.{action}"
    templates.env.globals["punch_button_key"] = lambda action: f"punch.do.{action}"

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
    # Deux temps (tâche 3.8) : le code seul montre l'écran de l'ouvrière sans rien enregistrer,
    # puis un bouton pointe. Le code passe par un champ caché, jamais par l'adresse.
    def no_store(response: Response) -> Response:
        response.headers["cache-control"] = "no-store"
        return response

    def code_page(request: Request, message: Message | None = None, error: str = "") -> Response:
        ctx = {"message": message, "error": error}
        return no_store(render(request, "punch.html", ctx, 422 if error else 200))

    def worker_page(
        request: Request,
        session: Session,
        worker: Worker,
        message: Message | None = None,
        error: str = "",
    ) -> Response:
        ctx = {
            "view": build_punch_view(session, worker, clock()),
            "code": worker.code,
            "message": message,
            "error": error,
            "back_seconds": BACK_SECONDS,
        }
        return no_store(render(request, "punch_worker.html", ctx, 422 if error else 200))

    @app.get("/pointage", response_class=HTMLResponse)
    def show_punch(request: Request) -> Response:
        return code_page(request)

    @app.post("/pointage")
    async def post_punch(request: Request) -> Response:
        form = await _form(request)
        action = _one(form, "action")
        kind = ACTIONS.get(action)
        if action and kind is None:
            return code_page(request, error="punch.error.kind")
        with factory() as session:
            try:
                worker = find_worker(session, _one(form, "code"))
            except UnknownWorkerError:
                return code_page(request, error="punch.error.unknown_worker")
            if kind is None:
                return worker_page(request, session, worker)
            card_id: int | None = None
            if kind in {PunchKind.CARD_START, PunchKind.CARD_END}:
                card_text = _one(form, "card")
                if not card_text.isdecimal():
                    return worker_page(request, session, worker, error="punch.error.unknown_card")
                card_id = int(card_text)
            at = clock()
            try:
                recorded = punch(session, worker.code, kind, at=at, card_id=card_id)
            except PunchRefusedError as err:
                session.rollback()
                return worker_page(request, session, worker, error=err.key)
            key = f"punch.ok.{kind.value}"
            if recorded.card_id is not None:
                key = _WITH_CARD.get(kind, key)
            message = (key, {"name": worker.first_name, "time": to_local(at).strftime("%H:%M")})
            session.commit()
            if kind in _STAYS:
                return worker_page(request, session, worker, message=message)
        return code_page(request, message=message)
