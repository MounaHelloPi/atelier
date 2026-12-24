"""Écran « Paramètres » (tâches 8.12 et 8.13, ADR 0044) : mode démo, compteur de l'assistant."""

from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.chat.meter import meter_on, set_meter
from atelier.demo_mode import DemoMode, DemoModeError
from atelier.web_forms import field, read_form

SETTINGS = "/parametres"


def register(app: FastAPI, templates: Jinja2Templates, demo: DemoMode | None) -> None:
    """`demo` : None si le mode est fixé au démarrage (ADR 0030) ou sans fichier de base."""

    factory: Callable[[], Session] = app.state.session_factory

    def page(request: Request, error: str | None = None) -> Response:
        with factory() as session:
            ctx = {"can_switch": demo is not None, "error": error, "meter": meter_on(session)}
        status = 422 if error else 200
        return templates.TemplateResponse(request, "settings.html", ctx, status_code=status)

    def change(request: Request, action: Callable[[DemoMode], None], after: str) -> Response:
        if demo is None:
            raise HTTPException(404)
        try:
            action(demo)
        except DemoModeError as err:
            return page(request, err.key)
        return RedirectResponse(after, status_code=303)

    @app.get(SETTINGS, response_class=HTMLResponse)
    def show_settings(request: Request) -> Response:
        return page(request)

    @app.post(f"{SETTINGS}/compteur")
    async def post_meter(request: Request) -> Response:
        on = field(await read_form(request), "compteur") == "oui"
        with factory() as session:
            set_meter(session, on)
            session.commit()
        return RedirectResponse(SETTINGS, status_code=303)

    @app.post(f"{SETTINGS}/demo")
    def post_on(request: Request) -> Response:
        return change(request, DemoMode.turn_on, "/")

    @app.post(f"{SETTINGS}/demo/quitter")
    def post_off(request: Request) -> Response:
        return change(request, DemoMode.turn_off, "/")

    @app.post(f"{SETTINGS}/demo/zero")
    def post_reset(request: Request) -> Response:
        return change(request, DemoMode.reset, "/")
