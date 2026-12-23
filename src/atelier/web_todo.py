"""Écran « À faire » (tâche 4.6) et nombre de décisions affiché dans le menu."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.home import build_decisions
from atelier.todo import build_todo


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def waiting() -> dict[str, int]:
        with factory() as session:
            kinds = [d.kind for d in build_decisions(session)]
        return {"all": len(kinds), "shipments": sum(k in {"ship", "resend"} for k in kinds)}

    templates.env.globals["waiting_decisions"] = waiting
    templates.env.globals["lot_name_key"] = lambda lot: f"lot.{lot.kind.value}"
    templates.env.globals["lot_state_key"] = lambda lot: f"lot.state.{lot.state.value}"

    @app.get("/a-faire", response_class=HTMLResponse)
    def show_todo(request: Request, commande: int | None = None) -> Response:
        with factory() as session:
            todo = build_todo(session, clock())
        launched = commande if any(o.id == commande for o in todo.orders) else None
        ctx = {"todo": todo, "launched": launched}
        return templates.TemplateResponse(request, "todo.html", ctx)
