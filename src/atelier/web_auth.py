"""Première connexion, connexion et déconnexion de la propriétaire (ADR 0034 et 0051).

Le mot de passe n'est jamais journalisé, affiché ni renvoyé dans un message d'erreur.
"""

import asyncio
from collections.abc import Awaitable, Callable
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from atelier.auth import (
    MIN_LENGTH,
    SESSION_HOURS,
    PasswordError,
    check_new_password,
    close_session,
    create_owner_password,
    find_session,
    hash_password,
    open_session,
    owner_password_hash,
    verify_password,
)
from atelier.events import record_event
from atelier.guards import ANONYMOUS, COOKIE_NAME, from_this_computer

# Délai fixe avant la réponse à chaque échec de connexion (ADR 0034 point 6), sans compteur.
FAILURE_DELAY_SECONDS = 2.0
MAX_PASSWORD_CHARS = 1024
MAX_NEXT_CHARS = 2048
MAX_FORM_BYTES = 16 * 1024
# Attente asynchrone : un échec n'occupe aucun fil du pool pendant le délai.
# Remplacée par les tests (horloge simulée ou délai réduit).
sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
REQUIRED_REASON = "requise"
CREATED_REASON = "deja-cree"
NOTICES = {REQUIRED_REASON: "login.required", CREATED_REASON: "login.already_created"}
SETUP_PATH = "/premiere-connexion"
SETUP_ERRORS = {
    "auth.error.too_short": "setup.error.too_short",
    "auth.error.mismatch": "setup.error.mismatch",
}


def safe_next(value: str | None) -> str:
    """Adresse locale seulement : un chemin absolu, jamais `//hote` ni `/\\hote`."""
    if not value or not value.startswith("/") or value.startswith(("//", "/\\")):
        return "/"
    if any(c in value for c in "\r\n\t\\"):
        return "/"
    return value


def register(app: FastAPI, templates: Jinja2Templates) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def page(
        request: Request, *, suite: str, error: bool, notice: str | None, status: int
    ) -> Response:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"suite": suite, "error": error, "notice": notice},
            status_code=status,
        )

    @app.get("/connexion", response_class=HTMLResponse)
    def login_form(
        request: Request, suite: str | None = None, motif: str | None = None
    ) -> Response:
        return page(
            request,
            suite=safe_next(suite),
            error=False,
            notice=NOTICES.get(motif or ""),
            status=200,
        )

    def start_session(db: Session) -> str:
        token = open_session(db)
        opened = find_session(db, token)
        record_event(
            db,
            kind="owner_login",
            entity="owner_session",
            entity_id=opened.id if opened else 0,
            actor="owner",
        )
        return token

    def enter(target: str, token: str) -> Response:
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=SESSION_HOURS * 3600,
            path="/",
            httponly=True,
            samesite="strict",
        )
        return response

    def check_and_open(password: str) -> str | None:
        """Bloquant (scrypt, base) : appelé hors de la boucle d'événements."""
        with factory() as db:
            stored = owner_password_hash(db)
            if stored is None or not password or not verify_password(password, stored):
                # Ni le mot de passe tenté ni sa longueur (ADR 0034 point 6).
                record_event(
                    db, kind="owner_login_failed", entity="owner", entity_id=0, actor=ANONYMOUS
                )
                db.commit()
                return None
            token = start_session(db)
            db.commit()
            return token

    async def read_form(request: Request) -> dict[str, list[str]]:
        """Corps urlencoded lu sans python-multipart (ADR 0034) ; trop long ou illisible : vide."""
        body = await request.body()
        if len(body) > MAX_FORM_BYTES:
            return {}
        try:
            return parse_qs(body.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError:
            return {}

    async def read_login_form(request: Request) -> tuple[str, str]:
        form = await read_form(request)
        password = form.get("password", [""])[0]
        suite = form.get("suite", ["/"])[0]
        if len(password) > MAX_PASSWORD_CHARS:
            password = ""
        if len(suite) > MAX_NEXT_CHARS:
            suite = "/"
        return password, suite

    @app.post("/connexion")
    async def login(request: Request) -> Response:
        password, suite = await read_login_form(request)
        target = safe_next(suite)
        token = await run_in_threadpool(check_and_open, password)
        del password
        if token is None:
            await sleep(FAILURE_DELAY_SECONDS)
            return page(request, suite=target, error=True, notice=None, status=401)
        return enter(target, token)

    def setup_page(request: Request, *, error: str | None = None, status: int = 200) -> Response:
        local = from_this_computer(request)
        return templates.TemplateResponse(
            request,
            "setup.html",
            {"error": error, "local": local, "min_length": MIN_LENGTH},
            status_code=status if local else 403,
        )

    def password_exists() -> bool:
        with factory() as db:
            return owner_password_hash(db) is not None

    def create_and_open(password: str) -> str | None:
        """Bloquant. None si un mot de passe existe déjà : il n'est pas remplacé."""
        password_hash = hash_password(password)
        with factory() as db:
            if not create_owner_password(db, password_hash):
                return None
            token = start_session(db)
            db.commit()
            return token

    @app.get(SETUP_PATH, response_class=HTMLResponse)
    def setup_form(request: Request) -> Response:
        if app.state.auth_disabled:
            return RedirectResponse("/", status_code=303)
        if password_exists():
            return RedirectResponse("/connexion", status_code=303)
        return setup_page(request)

    @app.post(SETUP_PATH)
    async def setup(request: Request) -> Response:
        """Un seul mot de passe créé, même après un double clic : le second envoi devient une
        connexion ordinaire, avec le même délai si le mot de passe est différent."""
        if app.state.auth_disabled:
            return RedirectResponse("/", status_code=303)
        form = await read_form(request)
        password = form.get("password", [""])[0]
        confirmation = form.get("confirmation", [""])[0]
        token = None
        if not await run_in_threadpool(password_exists):
            if not from_this_computer(request):
                return setup_page(request)
            if len(password) > MAX_PASSWORD_CHARS:
                return setup_page(request, error="setup.error.too_long", status=422)
            try:
                check_new_password(password, confirmation)
            except PasswordError as exc:
                return setup_page(request, error=SETUP_ERRORS[exc.key], status=422)
            token = await run_in_threadpool(create_and_open, password)
        if token is None:
            token = await run_in_threadpool(check_and_open, password[:MAX_PASSWORD_CHARS])
        if token is None:
            await sleep(FAILURE_DELAY_SECONDS)
            return RedirectResponse(f"/connexion?motif={CREATED_REASON}", status_code=303)
        return enter("/", token)

    @app.post("/deconnexion")
    def logout(request: Request) -> Response:
        token = request.cookies.get(COOKIE_NAME)
        if token:
            with factory() as db:
                current = find_session(db, token)
                close_session(db, token)
                if current is not None:
                    record_event(
                        db,
                        kind="owner_logout",
                        entity="owner_session",
                        entity_id=current.id,
                        actor="owner",
                    )
                db.commit()
        response = RedirectResponse("/connexion", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="strict")
        return response
