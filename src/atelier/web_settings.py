"""Écran « Paramètres » (tâche 8.13, ADR 0049) : compteur de l'assistant."""

from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.chat.meter import meter_on, set_meter
from atelier.web_forms import field, read_form

SETTINGS = "/parametres"


def register(app: FastAPI, templates: Jinja2Templates) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    @app.get(SETTINGS, response_class=HTMLResponse)
    def show_settings(request: Request) -> Response:
        with factory() as session:
            ctx = {"meter": meter_on(session)}
        return templates.TemplateResponse(request, "settings.html", ctx)

    @app.post(f"{SETTINGS}/compteur")
    async def post_meter(request: Request) -> Response:
        on = field(await read_form(request), "compteur") == "oui"
        with factory() as session:
            set_meter(session, on)
            session.commit()
        return RedirectResponse(SETTINGS, status_code=303)
