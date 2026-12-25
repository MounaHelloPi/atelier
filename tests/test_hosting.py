"""Atelier joignable depuis internet (ADR 0057) : protections en plus de celles du poste."""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func, select

from atelier import auth, web_auth
from atelier.auth import HASH_ENV
from atelier.config import SettingsError, load_settings
from atelier.db import create_all, make_engine
from atelier.guards import COOKIE_NAME, WORKSHOP_ROUTES
from atelier.i18n import translate
from atelier.main import INTERNET_HEADERS, create_app
from atelier.models import Event, OwnerCredential, OwnerSession, utcnow
from tests.database import database_url
from tests.owner import TEST_PASSWORD, define_owner_password

ROOT = Path(__file__).resolve().parent.parent
FORM = {"Content-Type": "application/x-www-form-urlencoded"}
CODE = "un-code-d-installation-fictif"
PASSWORD = "trois mots simples"


@pytest.fixture(autouse=True)
def hosted(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(web_auth, "sleep", record)
    monkeypatch.setattr(auth, "SCRYPT_N", 16)
    monkeypatch.delenv(HASH_ENV, raising=False)
    monkeypatch.setenv("ATELIER_HOSTED", "oui")
    monkeypatch.setenv("ATELIER_SETUP_CODE", CODE)
    return waits


@pytest.fixture
def app() -> FastAPI:
    application = create_app(database_url(), replan_check_seconds=None)
    create_all(application.state.engine)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with _browser(app) as c:
        yield c


def _browser(app: FastAPI, base_url: str = "https://atelier.example") -> TestClient:
    headers = {"X-Forwarded-For": "8.8.8.8"}
    return TestClient(app, base_url=base_url, headers=headers, follow_redirects=False)


def _create(client: TestClient, code: str):  # type: ignore[no-untyped-def]
    body = {"code": code, "password": PASSWORD, "confirmation": PASSWORD}
    return client.post(web_auth.SETUP_PATH, content=urlencode(body), headers=FORM)


def _login(client: TestClient, password: str = TEST_PASSWORD):  # type: ignore[no-untyped-def]
    return client.post("/connexion", content=urlencode({"password": password}), headers=FORM)


def _passwords(app: FastAPI) -> int:
    with app.state.session_factory() as db:
        return db.scalar(select(func.count()).select_from(OwnerCredential)) or 0


def test_first_password_is_created_from_afar_with_the_code(
    app: FastAPI, client: TestClient
) -> None:
    page = client.get(web_auth.SETUP_PATH)
    assert page.status_code == 200
    assert 'name="code"' in page.text
    assert CODE not in page.text
    created = _create(client, f" {CODE} ")
    assert created.headers["location"] == "/"
    assert client.get("/").status_code == 200


@pytest.mark.parametrize("code", ["", "un-autre-code", CODE[:-1], "é"])
def test_wrong_code_creates_nothing(
    app: FastAPI, client: TestClient, hosted: list[float], code: str
) -> None:
    response = _create(client, code)
    assert response.status_code == 403
    assert escape(translate("fr", "setup.error.code")) in response.text
    assert PASSWORD not in response.text
    assert hosted == [web_auth.FAILURE_DELAY_SECONDS]
    assert _passwords(app) == 0


@pytest.mark.parametrize("base_url", ["https://atelier.example", "http://localhost:8000"])
def test_without_a_code_nobody_creates_the_password(
    monkeypatch: pytest.MonkeyPatch, base_url: str
) -> None:
    """Même en se disant `localhost` : l'en-tête se falsifie."""
    monkeypatch.setenv("ATELIER_SETUP_CODE", "")
    app = create_app(database_url(), replan_check_seconds=None)
    create_all(app.state.engine)
    with TestClient(
        app, base_url=base_url, client=("127.0.0.1", 50000), follow_redirects=False
    ) as c:
        page = c.get(web_auth.SETUP_PATH)
        assert page.status_code == 403
        assert "<input" not in page.text
        assert _create(c, "").status_code == 403
    assert _passwords(app) == 0


def test_the_code_never_replaces_a_password(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    assert _create(client, CODE).headers["location"] == "/connexion?motif=deja-cree"
    assert _login(client).headers["location"] == "/"


def test_cookie_travels_on_https_only(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    assert "; Secure" in _login(client).headers["set-cookie"]
    assert "; Secure" in client.post("/deconnexion").headers["set-cookie"]


def test_workstation_cookie_still_works_on_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATELIER_HOSTED")
    app = create_app(database_url(), replan_check_seconds=None)
    create_all(app.state.engine)
    define_owner_password(app)
    with _browser(app, "http://localhost:8000") as c:
        response = _login(c)
        assert "Secure" not in response.headers["set-cookie"]
        assert "Strict-Transport-Security" not in response.headers
        assert c.get("/").status_code == 200


def test_punching_and_big_screen_ask_for_the_owner(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    for method, path in WORKSHOP_ROUTES:
        response = client.request(method, path, content="code=C01", headers=FORM)
        assert response.status_code == 303, (method, path)
        assert response.headers["location"].startswith("/connexion?")
    _login(client)
    for method, path in WORKSHOP_ROUTES:
        response = client.request(method, path, content="code=C01", headers=FORM)
        assert response.status_code != 303, (method, path)


def test_punching_does_not_extend_the_session(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    _login(client)
    with app.state.session_factory() as db:
        row = db.scalars(select(OwnerSession)).one()
        row.expires_at = utcnow() + timedelta(minutes=5)
        db.commit()
    client.get("/pointage")
    with app.state.session_factory() as db:
        left = db.scalars(select(OwnerSession)).one().expires_at - utcnow()
    assert left <= timedelta(minutes=5)


def test_login_stops_after_too_many_failures(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    for _ in range(web_auth.MAX_FAILURES):
        assert _login(client, "mauvais").status_code == 401
    blocked = _login(client)
    assert blocked.status_code == 429
    assert escape(translate("fr", "login.blocked")) in blocked.text
    assert COOKIE_NAME not in client.cookies
    # L'écran de création ne contourne pas la limite.
    assert _create(client, CODE).status_code == 429


def test_login_opens_again_after_the_window(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    define_owner_password(app)
    for _ in range(web_auth.MAX_FAILURES):
        _login(client, "mauvais")
    later = utcnow() + web_auth.FAILURE_WINDOW
    monkeypatch.setattr(web_auth, "utcnow", lambda: later)
    assert _login(client).status_code == 303


def test_simultaneous_attempts_do_not_pass_the_limit(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(lambda _: _login(client, "mauvais").status_code, range(24)))
    assert codes.count(401) == web_auth.MAX_FAILURES
    with app.state.session_factory() as db:
        failed = select(func.count()).where(Event.kind == "owner_login_failed")
        assert db.scalar(failed) == web_auth.MAX_FAILURES


@pytest.mark.parametrize("path", ["/connexion", "/health", "/static/atelier.css", "/inconnu"])
def test_every_answer_carries_the_internet_headers(
    app: FastAPI, client: TestClient, path: str
) -> None:
    define_owner_password(app)
    headers = client.get(path).headers
    for name, value in INTERNET_HEADERS.items():
        assert headers[name] == value


@pytest.mark.parametrize(
    ("name", "value"),
    [("ATELIER_HOSTED", "true"), ("ATELIER_HOSTED", "non"), ("ATELIER_SETUP_CODE", "court")],
)
def test_a_doubtful_setting_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(SettingsError, match=name):
        load_settings()


def test_the_code_is_never_printed() -> None:
    assert CODE not in repr(load_settings())


@pytest.mark.parametrize("prefix", ["postgresql://", "postgres://", "postgresql+psycopg://"])
def test_address_copied_from_the_database_host_is_accepted(
    monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    rest = "u:p%40ss@ep-x-pooler.eu-central-1.aws.neon.tech/db?sslmode=require"
    monkeypatch.setenv("DATABASE_URL", prefix + rest)
    url = load_settings().database_url
    assert url == "postgresql+psycopg://" + rest
    make_engine(url).dispose()


def _render() -> dict:
    return yaml.safe_load((ROOT / "render.yaml").read_text(encoding="utf-8"))


def test_render_costs_nothing_and_holds_no_secret() -> None:
    assert set(_render()) == {"services"}
    [service] = _render()["services"]
    assert service["plan"] == "free"
    env = {e["key"]: e for e in service["envVars"]}
    assert env["ATELIER_HOSTED"]["value"] == "oui"
    assert env["ATELIER_SETUP_CODE"] == {"key": "ATELIER_SETUP_CODE", "generateValue": True}
    for secret in ("DATABASE_URL", "ANTHROPIC_API_KEY"):
        assert env[secret] == {"key": secret, "sync": False}


def test_render_never_reaches_the_real_shop() -> None:
    [service] = _render()["services"]
    assert not [e["key"] for e in service["envVars"] if e["key"].startswith("ATELIER_SHOP")]


def test_render_starts_like_the_workstation() -> None:
    """Mêmes étapes que `compose.yaml` : une seule version de l'atelier (ADR 0052)."""
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    local = compose["services"]["atelier"]["command"][-1].split(" && ")
    script = (ROOT / "start.sh").read_text(encoding="utf-8").splitlines()
    assert "set -e" in script, "une étape ratée doit arrêter le démarrage"
    steps = [line for line in script if line and not line.startswith("#") and line != "set -e"]
    assert steps == [step.strip() for step in local]


def test_render_command_is_a_single_word() -> None:
    """Render ne lit pas les guillemets : une commande composée y est cherchée comme un programme
    (« not found », statut 127). Le script est dans l'image, et exécutable."""
    [service] = _render()["services"]
    assert service["dockerCommand"] == "/app/start.sh"
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "WORKDIR /app" in dockerfile and "COPY alembic.ini start.sh ./" in dockerfile
    assert os.access(ROOT / "start.sh", os.X_OK)
