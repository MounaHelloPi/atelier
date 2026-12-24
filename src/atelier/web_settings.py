"""Écran « Paramètres » (tâche 8.12, ADR 0044) : mode démo, remise à zéro de la démo."""

from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from atelier.demo_mode import DemoMode, DemoModeError

SETTINGS = "/parametres"


def register(app: FastAPI, templates: Jinja2Templates, demo: DemoMode | None) -> None:
    """`demo` : None si le mode est fixé au démarrage (ADR 0030) ou sans fichier de base."""

    def page(request: Request, error: str | None = None) -> Response:
        ctx = {"can_switch": demo is not None, "error": error}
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

    @app.post(f"{SETTINGS}/demo")
    def post_on(request: Request) -> Response:
        return change(request, DemoMode.turn_on, "/")

    @app.post(f"{SETTINGS}/demo/quitter")
    def post_off(request: Request) -> Response:
        return change(request, DemoMode.turn_off, "/")

    @app.post(f"{SETTINGS}/demo/zero")
    def post_reset(request: Request) -> Response:
        return change(request, DemoMode.reset, "/")
