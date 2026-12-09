"""Application FastAPI : `uvicorn --factory atelier.main:create_app`.

Pas d'application créée à l'import : aucune base n'est ouverte par un simple import.
"""

from collections.abc import Callable
from datetime import datetime
from functools import partial
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException

from atelier.clock import set_workshop_timezone, utc_now
from atelier.config import load_settings
from atelier.db import make_engine, make_session_factory
from atelier.i18n import translate
from atelier.planning.agent import AgentClient
from atelier.shop import FakeShop, HttpShop, ShopGateway
from atelier.web_board import register as register_board_screen
from atelier.web_cutting import register as register_cutting_screens
from atelier.web_orders import register as register_order_screens
from atelier.web_plan import default_agent_client
from atelier.web_plan import register as register_plan_screens
from atelier.web_punching import register as register_punching_screens

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"
PROBLEM = "application/problem+json"
_TITLES = {404: "error.not_found", 422: "error.validation"}


def _problem(
    locale: str, status: int, errors: list[dict[str, object]] | None = None
) -> JSONResponse:
    """Problème RFC 7807 : `title` vient du catalogue ; `errors` est une extension
    structurée (emplacement et type), jamais affichée telle quelle à l'écran."""
    body: dict[str, object] = {
        "type": "about:blank",
        "title": translate(locale, _TITLES.get(status, "error.internal")),
        "status": status,
    }
    if errors is not None:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type=PROBLEM)


def create_app(
    database_url: str | None = None,
    shop: ShopGateway | None = None,
    clock: Callable[[], datetime] = utc_now,
    agent_client: Callable[[], AgentClient] | None = None,
) -> FastAPI:
    """`shop` : adaptateur boutique. Par défaut : HTTP si `ATELIER_SHOP_URL` est défini,
    sinon l'adaptateur en mémoire, rempli avec les SKU fictifs de `ATELIER_DEMO_SKUS`."""
    settings = load_settings()
    set_workshop_timezone(settings.timezone)
    locale = settings.locale
    engine = make_engine(database_url or settings.database_url)

    app = FastAPI(title="atelier")
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    # Feuille de style servie depuis le dépôt (tâche 1.10) : aucun CDN.
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    templates = Jinja2Templates(directory=TEMPLATES_DIR)
    templates.env.globals["t"] = partial(translate, locale)
    templates.env.globals["locale"] = locale

    @app.exception_handler(HTTPException)
    async def _http_error(_req: Request, exc: HTTPException) -> JSONResponse:
        return _problem(locale, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
        return _problem(locale, 422, errors)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request, "home.html")

    if shop is None:
        if settings.shop_url and settings.shop_api_key:
            shop = HttpShop.connect(settings.shop_url, settings.shop_api_key)
        else:
            shop = FakeShop(dict.fromkeys(settings.demo_skus, "active"))
    register_order_screens(app, templates, shop, min_batches=settings.median_min_batches)
    register_punching_screens(app, templates, clock)
    register_cutting_screens(app, templates, default_batch_size=settings.default_batch_size)
    register_plan_screens(app, templates, settings, clock, agent_client or default_agent_client)
    register_board_screen(app, templates, clock)

    return app
