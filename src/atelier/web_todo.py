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

    def decision_count() -> int:
        with factory() as session:
            return len(build_decisions(session))

    templates.env.globals["decision_count"] = decision_count

    @app.get("/a-faire", response_class=HTMLResponse)
    def show_todo(request: Request) -> Response:
        with factory() as session:
            todo = build_todo(session, clock())
        return templates.TemplateResponse(request, "todo.html", {"todo": todo})
