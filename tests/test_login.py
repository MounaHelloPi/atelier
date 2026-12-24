"""Tâche 6.2b (ADR 0034 points 2 à 4, 6 et 8) : connexion, session et garde active."""

import re
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func, select

from atelier import guards, web_auth
from atelier.auth import HASH_ENV, IDLE_MINUTES, SESSION_HOURS, token_digest
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Base, OwnerSession, utcnow
from atelier.punching import create_worker
from tests.database import database_url
from tests.owner import TEST_HASH, TEST_PASSWORD, define_owner_password, login_owner

FORM = {"Content-Type": "application/x-www-form-urlencoded"}


@pytest.fixture(autouse=True)
def no_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Horloge simulée : le délai d'échec est enregistré, jamais attendu."""
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(web_auth, "sleep", record)
    monkeypatch.delenv(HASH_ENV, raising=False)
    return waits


@pytest.fixture
def app() -> FastAPI:
    application = create_app(database_url(), replan_check_seconds=None)
    create_all(application.state.engine)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, follow_redirects=False) as c:
        yield c


def _routes(app: FastAPI) -> list[tuple[str, str]]:
    pairs = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            path = re.sub(r"\{[^}]+\}", "1", route.path)
            pairs.extend((m, path) for m in sorted(route.methods))
    return pairs


def _owner_routes(app: FastAPI) -> list[tuple[str, str]]:
    return [
        (m, re.sub(r"\{[^}]+\}", "1", r.path))
        for r in app.routes
        if isinstance(r, APIRoute)
        for m in sorted(r.methods)
        if (m, r.path) not in guards.PUBLIC_ROUTES
    ]


def _counts(app: FastAPI) -> dict[str, int]:
    with app.state.session_factory() as db:
        return {
            t.name: db.scalar(select(func.count()).select_from(t)) or 0
            for t in Base.metadata.sorted_tables
        }


def _login(client: TestClient, password: str = TEST_PASSWORD, suite: str = "/"):  # type: ignore[no-untyped-def]
    return client.post(
        "/connexion", content=urlencode({"password": password, "suite": suite}), headers=FORM
    )


def test_without_password_nothing_opens_but_health_and_setup(
    app: FastAPI, client: TestClient
) -> None:
    for method, path in _routes(app):
        response = client.request(method, path)
        if (method, path) == ("GET", "/health"):
            assert response.status_code == 200
        elif path == web_auth.SETUP_PATH:
            assert response.status_code == 403  # `testserver` n'est pas le poste de l'atelier
        elif path in guards.WORKSHOP_PATHS:
            assert response.status_code == 503, (method, path)
            assert response.text == translate("fr", "auth.error.not_ready")
        else:
            assert response.status_code == 303, (method, path)
            assert response.headers["location"] == web_auth.SETUP_PATH


def test_invalid_env_hash_is_503_with_its_message(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(HASH_ENV, "pas-un-hache")
    response = client.get("/pointage")
    assert response.status_code == 503
    assert response.text == translate("fr", "auth.error.invalid_env_hash")


def test_env_hash_is_enough_to_log_in(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HASH_ENV, TEST_HASH)
    assert _login(client).status_code == 303
    assert client.get("/").status_code == 200


def test_every_owner_route_refused_without_session_and_nothing_written(
    app: FastAPI, client: TestClient
) -> None:
    define_owner_password(app)
    before = _counts(app)
    for method, path in _owner_routes(app):
        response = client.request(method, path, content="x=1", headers=FORM)
        assert response.status_code == 303, (method, path)
        location = urlsplit(response.headers["location"])
        assert location.path == "/connexion"
        query = parse_qs(location.query)
        assert query["suite"] == [path]
        assert query["motif"] == ["requise"]
    after = _counts(app)
    routes = _owner_routes(app)
    # Seul le journal change : un `access_denied` par refus (tâche 6.3), rien d'autre.
    assert after.pop("event") == before.pop("event") + len(routes)
    assert after == before


def test_refusal_keeps_the_query_and_shows_the_catalogue_message(
    app: FastAPI, client: TestClient
) -> None:
    define_owner_password(app)
    response = client.get("/plan?erreur=no_key")
    page = client.get(response.headers["location"])
    assert page.status_code == 200
    assert escape(translate("fr", "login.required")) in page.text
    assert 'value="/plan?erreur=no_key"' in page.text


def test_htmx_request_gets_401_with_hx_redirect(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    for method, path in (("GET", "/a-faire"), ("POST", "/chat")):
        response = client.request(method, path, headers={"HX-Request": "true"})
        assert response.status_code == 401
        assert response.headers["HX-Redirect"] == "/connexion?motif=requise"
    page = client.get("/connexion?motif=requise")
    assert escape(translate("fr", "login.required")) in page.text


@pytest.mark.parametrize(
    "path", ["/chat", "/chat/reessayer", "/chat/cartes/1/confirmer", "/chat/cartes/1/refuser"]
)
def test_chat_and_cards_require_the_owner(app: FastAPI, client: TestClient, path: str) -> None:
    define_owner_password(app)
    before = _counts(app)
    response = client.post(path, content="message=bonjour", headers=FORM)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/connexion?")
    after = _counts(app)
    assert after.pop("event") == before.pop("event") + 1  # access_denied (6.3)
    assert after == before


def test_public_routes_open_without_session(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    assert client.get("/pointage").status_code == 200
    assert client.get("/grand-ecran").status_code == 200
    assert client.get("/connexion").status_code == 200
    assert client.get("/static/atelier.css").status_code == 200
    posted = client.post("/pointage", content="code=INCONNU", headers=FORM)
    assert not posted.headers.get("location", "").startswith("/connexion")
    assert posted.status_code != 503


def test_login_page_has_one_field_and_no_menu_nor_chat(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    page = client.get("/connexion").text
    assert page.count("<input") == 2  # mot de passe et adresse de retour cachée
    assert 'type="password"' in page
    assert 'id="menu"' not in page and "chat-side" not in page
    assert escape(translate("fr", "login.title")) in page


def test_login_opens_a_session_with_a_strict_httponly_cookie(
    app: FastAPI, client: TestClient
) -> None:
    define_owner_password(app)
    response = _login(client, suite="/plan")
    assert response.status_code == 303
    assert response.headers["location"] == "/plan"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{guards.COOKIE_NAME}=")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie or "SameSite=Strict" in cookie
    assert "Path=/" in cookie
    assert "Max-Age=28800" in cookie
    token = client.cookies[guards.COOKIE_NAME]
    with app.state.session_factory() as db:
        row = db.scalars(select(OwnerSession)).one()
        assert row.token_hash == token_digest(token)
        assert token not in row.token_hash
        assert row.expires_at - row.created_at == timedelta(minutes=IDLE_MINUTES)
    assert client.get("/plan").status_code == 200


def test_new_token_at_each_login(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    _login(client)
    first = client.cookies[guards.COOKIE_NAME]
    _login(client)
    assert client.cookies[guards.COOKIE_NAME] != first


UNSAFE_NEXT = [
    "https://evil.example",
    "//evil",
    "\\\\evil",
    "/\\evil",
    "javascript:alert(1)",
    "//exemple.test/x",
    "/a\r\nb",
    "",
]
SAFE_NEXT = ["/", "/plan", "/plan?erreur=no_key", "/ordres/12"]


@pytest.mark.parametrize("value", UNSAFE_NEXT)
def test_safe_next_refuses_foreign_addresses(value: str) -> None:
    assert web_auth.safe_next(value) == "/"


@pytest.mark.parametrize("value", SAFE_NEXT)
def test_safe_next_keeps_local_paths(value: str) -> None:
    assert web_auth.safe_next(value) == value


@pytest.mark.parametrize("suite", UNSAFE_NEXT)
def test_next_url_is_local_only(app: FastAPI, client: TestClient, suite: str) -> None:
    define_owner_password(app)
    assert _login(client, suite=suite).headers["location"] == "/"
    page = client.get("/connexion", params={"suite": suite})
    assert 'value="/"' in page.text


@pytest.mark.parametrize("suite", SAFE_NEXT)
def test_next_url_local_path_is_followed(app: FastAPI, client: TestClient, suite: str) -> None:
    define_owner_password(app)
    assert _login(client, suite=suite).headers["location"] == suite


def test_failed_login_waits_two_seconds_and_stays_neutral(
    app: FastAPI, client: TestClient, no_wait: list[float]
) -> None:
    define_owner_password(app)
    response = _login(client, password="mauvais-mot-de-passe")
    assert response.status_code == 401
    assert no_wait == [2.0]
    assert "set-cookie" not in response.headers
    assert escape(translate("fr", "login.failed")) in response.text
    assert "mauvais-mot-de-passe" not in response.text
    _login(client, password="")
    assert no_wait == [2.0, 2.0]
    assert _login(client).status_code == 303  # aucun verrouillage
    assert no_wait == [2.0, 2.0]


def test_expired_session_is_refused(app: FastAPI, client: TestClient) -> None:
    login_owner(client)
    with app.state.session_factory() as db:
        row = db.scalars(select(OwnerSession)).one()
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.get("/").status_code == 303


def _shift(app: FastAPI, *, age: timedelta, left: timedelta) -> None:
    """Session ouverte il y a `age`, encore valable pendant `left`."""
    with app.state.session_factory() as db:
        row = db.scalars(select(OwnerSession)).one()
        row.created_at = utcnow() - age
        row.expires_at = utcnow() + left
        db.commit()


def _left(app: FastAPI) -> timedelta:
    with app.state.session_factory() as db:
        return db.scalars(select(OwnerSession)).one().expires_at - utcnow()


def test_owner_action_renews_the_session(app: FastAPI, client: TestClient) -> None:
    login_owner(client)
    _shift(app, age=timedelta(minutes=14), left=timedelta(minutes=1))
    assert client.get("/plan").status_code == 200
    assert _left(app) > timedelta(minutes=IDLE_MINUTES - 1)


def test_automatic_refresh_does_not_renew_the_session(app: FastAPI, client: TestClient) -> None:
    """L'accueil se recharge seul toutes les 30 s : laissé ouvert, il se ferme quand même."""
    login_owner(client)
    _shift(app, age=timedelta(minutes=14), left=timedelta(minutes=1))
    assert client.get("/", headers={"HX-Request": "true"}).status_code == 200
    assert _left(app) <= timedelta(minutes=1)


def test_session_never_outlives_its_maximum(app: FastAPI, client: TestClient) -> None:
    login_owner(client)
    _shift(app, age=timedelta(hours=SESSION_HOURS, minutes=-5), left=timedelta(minutes=1))
    assert client.get("/plan").status_code == 200
    assert _left(app) <= timedelta(minutes=5)


def test_punching_neither_closes_nor_renews_the_owner_session(
    app: FastAPI, client: TestClient
) -> None:
    login_owner(client)
    with app.state.session_factory() as db:
        create_worker(db, "C06", "Test", actor="owner")
        db.commit()
    _shift(app, age=timedelta(minutes=10), left=timedelta(minutes=5))
    punched = client.post("/pointage", content="code=C06&action=arrival", headers=FORM)
    assert punched.status_code == 200
    assert client.get("/grand-ecran").status_code == 200
    assert _left(app) <= timedelta(minutes=5)
    assert client.get("/").status_code == 200


def test_worker_reaches_no_owner_screen_once_the_session_is_idle(
    app: FastAPI, client: TestClient
) -> None:
    login_owner(client)
    _shift(app, age=timedelta(minutes=16), left=timedelta(seconds=-1))
    assert client.get("/pointage").status_code == 200
    for method, path in _owner_routes(app):
        response = client.request(method, path, content="x=1", headers=FORM)
        assert response.status_code == 303, (method, path)
        assert response.headers["location"].startswith("/connexion?")


@pytest.mark.parametrize(
    ("referer", "suite"),
    [
        ("http://testserver/ordres/1?x=2", "/ordres/1?x=2"),
        ("http://evil.example/ordres/1", "/ordres/1/lancer"),
    ],
)
def test_refused_post_returns_to_the_form_page(
    app: FastAPI, client: TestClient, referer: str, suite: str
) -> None:
    define_owner_password(app)
    response = client.post("/ordres/1/lancer", headers={"Referer": referer})
    assert parse_qs(urlsplit(response.headers["location"]).query)["suite"] == [suite]


def test_unknown_token_is_refused(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    client.cookies.set(guards.COOKIE_NAME, "jeton-invente")
    assert client.get("/").status_code == 303


def test_logout_closes_the_session(app: FastAPI, client: TestClient) -> None:
    login_owner(client)
    token = client.cookies[guards.COOKIE_NAME]
    response = client.post("/deconnexion")
    assert response.status_code == 303
    assert response.headers["location"] == "/connexion"
    assert f'{guards.COOKIE_NAME}=""' in response.headers["set-cookie"]
    with app.state.session_factory() as db:
        assert db.scalars(select(OwnerSession)).one().closed_at is not None
    client.cookies.set(guards.COOKIE_NAME, token)  # jeton réutilisé : refusé
    assert client.get("/").status_code == 303


def test_owner_screens_offer_logout(client: TestClient) -> None:
    login_owner(client)
    assert 'action="/deconnexion"' in client.get("/plus").text


def test_failed_logins_do_not_block_other_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pendant plusieurs échecs en attente (délai réel réduit), /health répond vite."""
    import asyncio
    import threading
    import time

    monkeypatch.setattr(web_auth, "sleep", asyncio.sleep)
    monkeypatch.setattr(web_auth, "FAILURE_DELAY_SECONDS", 1.0)
    # Base fichier : une connexion SQLite par fil (la base en mémoire est partagée).
    app = create_app(database_url(tmp_path / "atelier.db"), replan_check_seconds=None)
    create_all(app.state.engine)
    define_owner_password(app)
    with TestClient(app, follow_redirects=False) as c:
        results: list[int] = []

        def fail() -> None:
            results.append(_login(c, password="faux").status_code)

        threads = [threading.Thread(target=fail) for _ in range(12)]
        for t in threads:
            t.start()
        time.sleep(0.3)
        start = time.monotonic()
        assert c.get("/health").status_code == 200
        elapsed = time.monotonic() - start
        for t in threads:
            t.join()
    assert elapsed < 0.5
    assert results == [401] * 12
