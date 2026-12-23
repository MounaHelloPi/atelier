"""Connexion et déconnexion de la propriétaire (tâche 6.2b, ADR 0034 points 4, 6 et 8).

Le mot de passe n'est jamais journalisé, affiché ni renvoyé dans un message d'erreur.
"""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from atelier.auth import (
    SESSION_HOURS,
    close_session,
    find_session,
    open_session,
    owner_password_hash,
    verify_password,
)
from atelier.events import record_event
from atelier.guards import ANONYMOUS, COOKIE_NAME

# Délai fixe avant la réponse à chaque échec de connexion (ADR 0034 point 6), sans compteur.
FAILURE_DELAY_SECONDS = 2.0
MAX_PASSWORD_CHARS = 1024
MAX_NEXT_CHARS = 2048
MAX_FORM_BYTES = 16 * 1024
# Attente asynchrone : un échec n'occupe aucun fil du pool pendant le délai.
# Remplacée par les tests (horloge simulée ou délai réduit).
sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
REQUIRED_REASON = "requise"


def safe_next(value: str | None) -> str:
    """Adresse locale seulement : un chemin absolu, jamais `//hote` ni `/\\hote`."""
    if not value or not value.startswith("/") or value.startswith(("//", "/\\")):
        return "/"
    if any(c in value for c in "\r\n\t\\"):
        return "/"
    return value


def register(app: FastAPI, templates: Jinja2Templates) -> None:
    factory: Callable[[], AbstractContextManager[Session]] = app.state.auth_sessions

    def page(request: Request, *, suite: str, error: bool, notice: bool, status: int) -> Response:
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
            notice=motif == REQUIRED_REASON,
            status=200,
        )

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
            token = open_session(db)
            opened = find_session(db, token)
            record_event(
                db,
                kind="owner_login",
                entity="owner_session",
                entity_id=opened.id if opened else 0,
                actor="owner",
            )
            db.commit()
            return token

    async def read_login_form(request: Request) -> tuple[str, str]:
        """Corps urlencoded lu sans python-multipart (ADR 0034) ; trop long ou illisible : vide."""
        body = await request.body()
        if len(body) > MAX_FORM_BYTES:
            return "", "/"
        try:
            form = parse_qs(body.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError:
            return "", "/"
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
            return page(request, suite=target, error=True, notice=False, status=401)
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
