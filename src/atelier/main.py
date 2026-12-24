"""Application FastAPI : `uvicorn --factory atelier.main:create_app`.

Pas d'application créée à l'import : aucune base n'est ouverte par un simple import.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException

from atelier.clock import from_local, set_workshop_timezone, simulate, utc_now
from atelier.config import Settings, load_settings
from atelier.db import make_engine, make_session_factory
from atelier.events import record_event
from atelier.guards import (
    OriginRefusedError,
    OwnerRequiredError,
    RefusalLimiter,
    SetupRequiredError,
    UnreadablePasswordError,
    require_owner,
)
from atelier.i18n import translate
from atelier.models import ChatMessage, Punch
from atelier.planning.agent import AgentClient
from atelier.planning.auto import replan_after_exits
from atelier.shop import FakeShop, HttpShop, ShopGateway
from atelier.web_auth import REQUIRED_REASON, SETUP_PATH
from atelier.web_auth import register as register_auth_screens
from atelier.web_board import register as register_board_screen
from atelier.web_chat import register as register_chat
from atelier.web_corrections import register as register_correction_screens
from atelier.web_cutting import register as register_cutting_screens
from atelier.web_day import register as register_day_screens
from atelier.web_home import register as register_home_screen
from atelier.web_machines import register as register_machine_screens
from atelier.web_orders import register as register_order_screens
from atelier.web_picks import register as register_picks_screen
from atelier.web_plan import default_agent_client
from atelier.web_plan import register as register_plan_screens
from atelier.web_punching import register as register_punching_screens
from atelier.web_settings import register as register_settings_screen
from atelier.web_todo import register as register_todo_screen
from atelier.web_urgent import register as register_urgent_screen

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"
PROBLEM = "application/problem+json"
_TITLES = {404: "error.not_found", 422: "error.validation"}
logger = logging.getLogger(__name__)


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


def _record_auth_disabled(engine: Engine, factory: Callable[[], Session]) -> None:
    """Démarrage sans connexion tracé (`auth_disabled_start`). Base sans tables : rien à
    écrire, l'avertissement suffit (la migration vient d'abord, `compose.secours.yaml`)."""
    logger.warning("ATELIER_AUTH=desactivee: owner login disabled (demo mode)")
    if not inspect(engine).has_table("event"):
        return
    with factory() as db:
        record_event(db, kind="auth_disabled_start", entity="owner", entity_id=0, actor="system")
        db.commit()


def demo_clock(start: datetime, factory: Callable[[], Session]) -> Callable[[], datetime]:
    """Heure simulée : part de `start` et avance comme une vraie horloge. Après un redémarrage,
    elle repart du dernier moment enregistré : sinon les pointages suivants seraient refusés."""
    origin: datetime | None = None
    started = time.monotonic()

    def now() -> datetime:
        nonlocal origin
        if origin is None:
            with factory() as session:
                seen = [session.scalar(select(func.max(c))) for c in (Punch.at, ChatMessage.at)]
            origin = max([start, *(at for at in seen if at is not None)])
        return origin + timedelta(seconds=int(time.monotonic() - started))

    return now


def create_app(
    database_url: str | None = None,
    shop: ShopGateway | None = None,
    clock: Callable[[], datetime] = utc_now,
    agent_client: Callable[[], AgentClient] | None = None,
    replan_check_seconds: float | None = 60.0,
) -> FastAPI:
    """`shop` : adaptateur boutique. Par défaut : HTTP si `ATELIER_SHOP_URL` est défini,
    sinon l'adaptateur en mémoire, rempli avec les SKU fictifs de `ATELIER_DEMO_SKUS`.
    `replan_check_seconds` : intervalle de la tâche de fond qui demande un plan après une
    sortie sans retour (tâche 2.2) ; None la désactive."""
    settings = load_settings()
    set_workshop_timezone(settings.timezone)
    url = database_url or settings.database_url
    engine = make_engine(url)
    session_factory = make_session_factory(engine)
    demo_now = settings.demo_now
    simulate(demo_clock(from_local(demo_now), session_factory) if demo_now else None)
    client_factory = agent_client or default_agent_client

    if shop is None:
        if settings.shop_url and settings.shop_api_key:
            shop = HttpShop.connect(settings.shop_url, settings.shop_api_key)
        else:
            shop = FakeShop(dict.fromkeys(settings.demo_skus, "active"))

    def check_exits() -> None:
        replan_after_exits(
            session_factory,
            at=clock(),
            minutes=settings.exit_replan_minutes,
            min_batches=settings.median_min_batches,
            locale=settings.locale,
        )

    async def watch_exits(interval: float) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                # Base bloquante : dans un fil à part, le serveur reste libre.
                await asyncio.to_thread(check_exits)
            except Exception:  # la surveillance ne s'arrête jamais sur une erreur
                logger.exception("exit watch failed")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        task = None
        if replan_check_seconds is not None:
            task = asyncio.create_task(watch_exits(replan_check_seconds))
        yield
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = _build_app(
        settings,
        engine,
        shop,
        clock,
        client_factory,
        lifespan=lifespan,
    )
    return app


def _build_app(
    settings: Settings,
    engine: Engine,
    shop: ShopGateway,
    clock: Callable[[], datetime],
    client_factory: Callable[[], AgentClient],
    *,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    """Une application complète sur une base."""
    locale = settings.locale
    session_factory = make_session_factory(engine)
    # Garde par défaut sur toutes les routes, documentation automatique coupée (ADR 0034).
    app = FastAPI(
        title="atelier",
        lifespan=lifespan,
        dependencies=[Depends(require_owner)],
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.refusal_limiter = RefusalLimiter(utc_now)
    app.state.auth_disabled = settings.auth_disabled
    if settings.auth_disabled:
        _record_auth_disabled(engine, session_factory)
    # Feuille de style servie depuis le dépôt (tâche 1.10) : aucun CDN.
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    templates = Jinja2Templates(directory=TEMPLATES_DIR)
    templates.env.globals["t"] = partial(translate, locale)
    templates.env.globals["locale"] = locale
    # Adresse différente à chaque changement de style : le navigateur ne garde pas l'ancien.
    templates.env.globals["style_version"] = lambda: int(
        max((STATIC_DIR / name).stat().st_mtime for name in ("atelier.css", "atelier.js"))
    )
    templates.env.globals["demo_mode"] = settings.demo_now is not None
    templates.env.globals["auth_disabled"] = settings.auth_disabled

    @app.exception_handler(HTTPException)
    async def _http_error(_req: Request, exc: HTTPException) -> JSONResponse:
        return _problem(locale, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [{"loc": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
        return _problem(locale, 422, errors)

    @app.exception_handler(DataError)
    async def _refused_by_database(_req: Request, exc: DataError) -> JSONResponse:
        """PostgreSQL refuse un texte trop long ou un nombre trop grand, que SQLite acceptait.
        Les formulaires posent déjà ces limites : ceci ne sert qu'à une saisie hors formulaire."""
        logger.warning("value refused by the database: %s", type(exc.orig).__name__)
        return _problem(locale, 422)

    @app.exception_handler(UnreadablePasswordError)
    async def _unreadable_password(_req: Request, exc: UnreadablePasswordError) -> Response:
        return PlainTextResponse(translate(locale, exc.key), status_code=503)

    @app.exception_handler(SetupRequiredError)
    async def _setup_required(req: Request, _exc: SetupRequiredError) -> Response:
        if req.headers.get("HX-Request"):
            return Response(status_code=401, headers={"HX-Redirect": SETUP_PATH})
        return RedirectResponse(SETUP_PATH, status_code=303)

    @app.exception_handler(OriginRefusedError)
    async def _origin_refused(_req: Request, _exc: OriginRefusedError) -> Response:
        return PlainTextResponse(translate(locale, "auth.error.origin"), status_code=403)

    @app.exception_handler(OwnerRequiredError)
    async def _owner_required(req: Request, exc: OwnerRequiredError) -> Response:
        if req.headers.get("HX-Request"):
            # htmx ne suit pas une redirection 303 comme une page (ADR 0034 point 2).
            # Le chemin d'un appel htmx n'est pas celui de la page : pas de `suite`.
            hx_target = "/connexion?" + urlencode({"motif": REQUIRED_REASON})
            return Response(status_code=401, headers={"HX-Redirect": hx_target})
        query = urlencode({"suite": exc.next_url, "motif": REQUIRED_REASON})
        return RedirectResponse(f"/connexion?{query}", status_code=303)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    register_auth_screens(app, templates)
    register_chat(app, templates, settings, clock, client_factory, shop)
    register_home_screen(
        app, templates, clock, min_batches=settings.median_min_batches, locale=locale
    )
    register_todo_screen(app, templates, clock)
    register_day_screens(app, templates, settings, clock, client_factory, shop)
    register_picks_screen(app, templates, clock)
    register_urgent_screen(app, templates, settings, clock)
    register_order_screens(
        app,
        templates,
        shop,
        min_batches=settings.median_min_batches,
        clock=clock,
        locale=locale,
    )
    register_punching_screens(app, templates, clock)
    register_cutting_screens(app, templates, default_batch_size=settings.default_batch_size)
    register_plan_screens(app, templates, settings, clock)
    register_board_screen(app, templates, clock)
    register_correction_screens(app, templates, clock)
    register_machine_screens(app, templates, clock, locale)
    register_settings_screen(app, templates)

    return app
