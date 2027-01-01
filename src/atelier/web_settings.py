"""Écran « Paramètres » (tâches 8.13 et 8.31) : modèle et compteur de l'assistant."""

from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.chat.meter import meter_on, set_meter
from atelier.chat.model_choice import choose_model, chosen_model
from atelier.config import Settings
from atelier.llm.providers import available_models, sources
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER

SETTINGS = "/parametres"


def register(app: FastAPI, templates: Jinja2Templates, settings: Settings) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.filters["price"] = lambda dollars: f"{dollars:g}".replace(".", ",")

    @app.get(SETTINGS, response_class=HTMLResponse)
    def show_settings(request: Request) -> Response:
        providers = sources(settings)
        with factory() as session:
            chosen, meter = chosen_model(session), meter_on(session)
        # Le modèle essayé en premier : un choix dont la clé a disparu ne compte plus.
        names = [m.model for p in providers if p.ready for m in p.models]
        used = chosen if chosen in names else next(iter(names), None)
        ctx = {
            "meter": meter,
            "claude": providers[:1],
            "backups": providers[1:],
            "used": used,
            "hosted": settings.hosted,
        }
        return templates.TemplateResponse(request, "settings.html", ctx)

    @app.post(f"{SETTINGS}/modele")
    async def post_model(request: Request) -> Response:
        model = field(await read_form(request), "modele")
        if model not in {m.model for m in available_models(settings)}:
            raise HTTPException(422)
        with factory() as session:
            choose_model(session, model, actor=OWNER)
            session.commit()
        return RedirectResponse(SETTINGS, status_code=303)

    @app.post(f"{SETTINGS}/compteur")
    async def post_meter(request: Request) -> Response:
        on = field(await read_form(request), "compteur") == "oui"
        with factory() as session:
            set_meter(session, on)
            session.commit()
        return RedirectResponse(SETTINGS, status_code=303)
