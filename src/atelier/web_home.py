"""Écran d'accueil (tâche 3.7, ADR 0027) : une question, un bouton, puis ce qui attend une
décision. La page se met à jour seule avec htmx : le navigateur redemande « / » et n'en garde que
le bloc `#today`, sans route dédiée. « Plus » range les écrans qui ne servent pas chaque jour."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.day import URLS, Day, build_day
from atelier.garments import garment
from atelier.home import build_home

DECISIONS_SHOWN = 3


@dataclass(frozen=True)
class Hero:
    """La question du moment : titre `key` au catalogue, texte `<key>.text`, bouton `<key>.act`."""

    key: str
    url: str


def hero_of(day: Day, *, plan_waits: bool) -> Hero:
    if not day.anyone_present:
        return Hero("home.hero.team", URLS["team"])
    if plan_waits:
        return Hero("home.hero.validate", "/plan")
    if not day.open_cards:
        return Hero("home.hero.order", URLS["orders"])
    if next(step for step in day.steps if step.key == "plan").done:
        return Hero("home.hero.ready", "/plan")
    return Hero("home.hero.choose", URLS["plan"])


def register(
    app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime], *, min_batches: int
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["decision_key"] = lambda d: f"home.decision.{d.kind}"
    templates.env.globals["decision_label"] = lambda part, d: f"decision.{part}.{d.kind}"
    templates.env.globals["garment_of"] = garment

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> Response:
        now = clock()
        with factory() as session:
            view = build_home(session, now)
            day = build_day(session, now, min_batches=min_batches)
        today = workshop_day(now)
        ctx = {
            "home": view,
            "hero": hero_of(day, plan_waits=any(d.kind == "plan" for d in view.decisions)),
            "shown": DECISIONS_SHOWN,
            "weekday_key": f"date.weekday.{today.weekday()}",
            "month_key": f"date.month.{today.month}",
            "day": today.day,
        }
        return templates.TemplateResponse(request, "home.html", ctx)

    @app.get("/plus", response_class=HTMLResponse)
    def more(request: Request) -> Response:
        return templates.TemplateResponse(request, "more.html", {})
