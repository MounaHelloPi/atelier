"""Écran d'accueil (tâche 3.7, ADR 0027) : une question, un bouton, puis ce qui attend une
décision. La page se met à jour seule avec htmx : le navigateur redemande « / » et n'en garde que
le bloc `#today`, sans route dédiée. « Plus » range les écrans qui ne servent pas chaque jour."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.day import URLS, Day, build_day
from atelier.garments import garment
from atelier.home import build_home, build_more, setup_steps
from atelier.i18n import translate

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
    return Hero("home.hero.choose", "/planifier")


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    clock: Callable[[], datetime],
    *,
    min_batches: int,
    locale: str,
) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def long_date(day: date) -> str:
        """« vendredi 15 janvier », « lundi 1er février »."""
        return translate(
            locale,
            "home.date",
            weekday=translate(locale, f"date.weekday.{day.weekday()}"),
            day="1er" if day.day == 1 else day.day,
            month=translate(locale, f"date.month.{day.month}"),
        )

    templates.env.globals["decision_label"] = lambda part, d: f"decision.{part}.{d.kind}"
    templates.env.globals["setup_key"] = lambda step: f"setup.{step.key}"
    templates.env.globals["garment_of"] = garment
    templates.env.globals["long_date"] = long_date

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> Response:
        now = clock()
        with factory() as session:
            todo = setup_steps(session)
            if not todo[-1].done:  # sans article, rien à fabriquer ni à planifier
                start = {
                    "steps": todo,
                    "next": next(step for step in todo if not step.done),
                    "today": workshop_day(now),
                }
                return templates.TemplateResponse(request, "home_empty.html", start)
            view = build_home(session, now)
            day = build_day(session, now, min_batches=min_batches)
        today = workshop_day(now)
        ctx = {
            "home": view,
            "hero": hero_of(day, plan_waits=any(d.kind == "plan" for d in view.decisions)),
            "shown": DECISIONS_SHOWN,
            "today": today,
        }
        return templates.TemplateResponse(request, "home.html", ctx)

    @app.get("/plus", response_class=HTMLResponse)
    def more(request: Request) -> Response:
        now = clock()
        with factory() as session:
            ctx = {"more": build_more(session, now)}
        return templates.TemplateResponse(request, "more.html", ctx)
