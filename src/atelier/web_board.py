"""Grand écran (tâche 1.7) : page en lecture seule, rechargée toute seule."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.board import build_board

# htmx remplace le tableau sans recharger la page : une coupure du serveur laisse le dernier
# affichage. Sans JavaScript, la balise meta recharge la page entière.
REFRESH_SECONDS = 30


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    @app.get("/grand-ecran", response_class=HTMLResponse)
    def show_board(request: Request) -> Response:
        with factory() as session:
            rows = build_board(session, clock())
        return templates.TemplateResponse(
            request, "board.html", {"rows": rows, "refresh": REFRESH_SECONDS}
        )
