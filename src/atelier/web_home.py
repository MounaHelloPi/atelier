"""Écran d'accueil (tâche 3.7, ADR 0027). La page se met à jour seule avec htmx : le
navigateur redemande « / » et n'en garde que le bloc `#today`, sans route dédiée."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.day import build_day
from atelier.home import build_home


def register(
    app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime], *, min_batches: int
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["decision_key"] = lambda d: f"home.decision.{d.kind}"

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> Response:
        now = clock()
        with factory() as session:
            view = build_home(session, now)
            guide = build_day(session, now, min_batches=min_batches)
        today = workshop_day(now)
        ctx = {
            "home": view,
            "guide": guide,
            "weekday_key": f"date.weekday.{today.weekday()}",
            "month_key": f"date.month.{today.month}",
            "day": today.day,
        }
        return templates.TemplateResponse(request, "home.html", ctx)
