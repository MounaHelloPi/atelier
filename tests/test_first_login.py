"""Première connexion : la propriétaire crée son mot de passe à l'écran (ADR 0051)."""

import threading
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func, select

from atelier import auth, web_auth
from atelier.auth import HASH_ENV, MIN_LENGTH, verify_password
from atelier.db import create_all
from atelier.guards import COOKIE_NAME
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Event, OwnerCredential, OwnerSession
from tests.database import database_url
from tests.owner import TEST_HASH, define_owner_password

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
PASSWORD = "trois mots simples"
SETUP = web_auth.SETUP_PATH
DOCKER_GATEWAY = "172.18.0.1"


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []

    async def record(seconds: float) -> None:
        recorded.append(seconds)

    monkeypatch.setattr(web_auth, "sleep", record)
    monkeypatch.setattr(auth, "SCRYPT_N", 16)
    monkeypatch.delenv(HASH_ENV, raising=False)
    return recorded


@pytest.fixture
def app() -> FastAPI:
    application = create_app(database_url(), replan_check_seconds=None)
    create_all(application.state.engine)
    return application


def _browser(
    app: FastAPI, base_url: str = "http://localhost:8000", address: str = DOCKER_GATEWAY
) -> TestClient:
    return TestClient(app, base_url=base_url, client=(address, 50000), follow_redirects=False)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with _browser(app) as c:
        yield c


def _create(client: TestClient, password: str = PASSWORD, confirmation: str | None = None):  # type: ignore[no-untyped-def]
    body = {
        "password": password,
        "confirmation": password if confirmation is None else confirmation,
    }
    return client.post(SETUP, content=urlencode(body), headers=FORM)


def _stored(app: FastAPI) -> list[str]:
    with app.state.session_factory() as db:
        return list(db.scalars(select(OwnerCredential.password_hash)))


def _kinds(app: FastAPI) -> list[str]:
    with app.state.session_factory() as db:
        return list(db.scalars(select(Event.kind).order_by(Event.id)))


@pytest.mark.parametrize("path", ["/", "/connexion", "/plan", "/pointage", "/grand-ecran"])
def test_first_visit_leads_to_the_creation_screen(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"] == SETUP
    page = client.get(SETUP)
    assert page.status_code == 200
    assert page.text.count('type="password"') == 2
    assert escape(translate("fr", "setup.password_hint", min=MIN_LENGTH)) in page.text
    assert 'id="menu"' not in page.text and "chat-side" not in page.text


def test_htmx_request_is_sent_to_the_creation_screen(client: TestClient) -> None:
    response = client.get("/", headers={"HX-Request": "true"})
    assert response.status_code == 401
    assert response.headers["HX-Redirect"] == SETUP


def test_creation_hashes_the_password_and_opens_the_workshop(
    app: FastAPI, client: TestClient
) -> None:
    response = _create(client)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/").status_code == 200
    [stored] = _stored(app)
    assert PASSWORD not in stored
    assert verify_password(PASSWORD, stored)
    assert _kinds(app) == ["owner_password_set", "owner_login"]


def test_next_visit_is_the_ordinary_login(app: FastAPI, client: TestClient) -> None:
    _create(client)
    client.post("/deconnexion")
    assert client.get(SETUP).headers["location"] == "/connexion"
    assert client.get("/connexion").status_code == 200
    login = client.post("/connexion", content=urlencode({"password": PASSWORD}), headers=FORM)
    assert login.headers["location"] == "/"


@pytest.mark.parametrize(
    ("password", "confirmation", "key"),
    [
        ("court", "court", "setup.error.too_short"),
        ("", "", "setup.error.too_short"),
        (PASSWORD, "trois mots simple", "setup.error.mismatch"),
        ("x" * 1025, "x" * 1025, "setup.error.too_long"),
    ],
)
def test_refusal_says_what_to_do_and_writes_nothing(
    app: FastAPI, client: TestClient, password: str, confirmation: str, key: str
) -> None:
    response = _create(client, password, confirmation)
    assert response.status_code == 422
    assert escape(translate("fr", key, min=MIN_LENGTH)) in response.text
    assert not password or f'"{password}"' not in response.text
    assert COOKIE_NAME not in client.cookies
    assert _stored(app) == []


def test_existing_password_is_never_replaced(
    app: FastAPI, client: TestClient, waits: list[float]
) -> None:
    define_owner_password(app)
    response = _create(client)
    assert response.headers["location"] == "/connexion?motif=deja-cree"
    assert "set-cookie" not in response.headers
    assert waits == [web_auth.FAILURE_DELAY_SECONDS]  # comme un essai de connexion raté
    assert _stored(app) == [TEST_HASH]
    page = client.get(response.headers["location"])
    assert escape(translate("fr", "login.already_created")) in page.text


def test_password_from_the_environment_closes_the_creation(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(HASH_ENV, TEST_HASH)
    assert client.get(SETUP).headers["location"] == "/connexion"
    assert _create(client).headers["location"].startswith("/connexion")
    assert _stored(app) == []


def test_second_click_still_enters(app: FastAPI, client: TestClient) -> None:
    _create(client)
    client.cookies.clear()
    assert _create(client).headers["location"] == "/"
    assert client.get("/").status_code == 200
    assert _kinds(app).count("owner_password_set") == 1


def test_simultaneous_creations_keep_one_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Les deux envois ont vu une base sans mot de passe avant d'écrire : la base tranche."""
    app = create_app(database_url(tmp_path / "atelier.db"), replan_check_seconds=None)
    create_all(app.state.engine)
    together = threading.Barrier(2, timeout=10)
    lookup = auth.owner_password_hash

    def lookup_together(session):  # type: ignore[no-untyped-def]
        found = lookup(session)
        if found is None:
            session.rollback()  # aucune lecture gardée ouverte pendant l'attente
            together.wait()
        return found

    monkeypatch.setattr(auth, "owner_password_hash", lookup_together)
    results: list[bool] = []

    def create(password: str) -> None:
        with app.state.session_factory() as db:
            created = auth.create_owner_password(db, auth.hash_password(password))
            db.commit()
            results.append(created)

    threads = [threading.Thread(target=create, args=(f"{PASSWORD} {n}",)) for n in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [False, True]
    assert len(_stored(app)) == 1
    app.state.engine.dispose()


@pytest.mark.parametrize(
    ("base_url", "address", "headers"),
    [
        ("http://192.168.1.20:8000", "192.168.1.30", {}),
        ("https://atelier.example", "172.18.0.1", {}),
        ("http://localhost:8000", "8.8.8.8", {}),
        ("http://localhost:8000", "172.18.0.1", {"X-Forwarded-For": "8.8.8.8"}),
        ("http://localhost:8000", "172.18.0.1", {"Forwarded": "for=8.8.8.8"}),
    ],
)
def test_creation_refused_away_from_the_workshop_computer(
    app: FastAPI, base_url: str, address: str, headers: dict[str, str]
) -> None:
    with _browser(app, base_url, address) as c:
        c.headers.update(headers)
        page = c.get(SETUP)
        assert page.status_code == 403
        assert "<input" not in page.text
        assert escape(translate("fr", "setup.remote")) in page.text
        assert _create(c).status_code == 403
    assert _stored(app) == []


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "[::1]:8000"])
def test_creation_open_on_the_workshop_computer(app: FastAPI, host: str) -> None:
    with _browser(app, f"http://{host}", "127.0.0.1") as c:
        assert c.get(SETUP).status_code == 200


def test_creation_from_another_site_is_refused(app: FastAPI, client: TestClient) -> None:
    client.headers["Origin"] = "http://evil.example"
    assert _create(client).status_code == 403
    assert _stored(app) == []


def test_no_creation_when_login_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", "2027-01-15T09:00")
    monkeypatch.setenv("ATELIER_AUTH", "desactivee")
    app = create_app(database_url(), replan_check_seconds=None)
    create_all(app.state.engine)
    with _browser(app) as c:
        assert c.get(SETUP).headers["location"] == "/"
        assert _create(c).headers["location"] == "/"
    assert _stored(app) == []


def test_command_line_still_replaces_the_password(app: FastAPI, client: TestClient) -> None:
    _create(client)
    define_owner_password(app)
    assert _stored(app) == [TEST_HASH]
    with app.state.session_factory() as db:
        still_open = select(func.count()).where(OwnerSession.closed_at.is_(None))
        assert db.scalar(still_open) == 0
