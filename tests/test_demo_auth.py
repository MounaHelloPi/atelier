"""Tâche 6.4 : `ATELIER_AUTH`, plan B du mode démo (ADR 0034 point 7)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from atelier.config import SettingsError, load_settings
from atelier.db import create_all, make_engine
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Event
from tests.database import database_url
from tests.owner import define_owner_password, login_owner

DEMO_NOW = "2027-01-15T09:00"
BANNER = translate("fr", "auth.disabled_banner")


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> Iterator[str]:
    url = database_url(tmp_path / "auth.db")
    create_all(make_engine(url))
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("ATELIER_AUTH", raising=False)
    monkeypatch.delenv("ATELIER_DEMO_NOW", raising=False)
    monkeypatch.delenv("ATELIER_OWNER_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("ATELIER_SHOP_URL", raising=False)
    yield url


def _app(url: str):
    return create_app(url, replan_check_seconds=None)


def test_default_is_active_even_in_demo_mode(env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    assert load_settings().auth_disabled is False
    app = _app(env)
    with TestClient(app) as c:
        define_owner_password(app)
        home = c.get("/", follow_redirects=False)
        assert home.status_code == 303
        assert home.headers["location"].startswith("/connexion")
        assert BANNER not in c.get("/pointage").text
        login_owner(c)
        page = c.get("/")
        assert page.status_code == 200
        assert BANNER not in page.text


def test_explicit_active_is_accepted(env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_AUTH", "active")
    assert load_settings().auth_disabled is False


def test_disabled_outside_demo_refuses_to_start(env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_AUTH", "desactivee")
    with pytest.raises(SettingsError) as error:
        _app(env)
    assert str(error.value) == translate("fr", "auth.error.auth_outside_demo")


@pytest.mark.parametrize("value", ["off", "désactivée", "false", "ACTIVE"])
def test_unknown_value_refuses_to_start(
    env: str, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    monkeypatch.setenv("ATELIER_AUTH", value)
    with pytest.raises(SettingsError) as error:
        _app(env)
    assert str(error.value) == translate("fr", "auth.error.auth_unknown", value=value)


@pytest.fixture
def disabled(env: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    monkeypatch.setenv("ATELIER_AUTH", "desactivee")
    with TestClient(_app(env)) as c:
        yield c


def test_disabled_in_demo_opens_owner_screens_without_password(disabled: TestClient) -> None:
    for path in ("/", "/plan", "/ordres", "/envois", "/a-faire"):
        page = disabled.get(path, follow_redirects=False)
        assert page.status_code == 200, path
        assert BANNER in page.text, path


def test_banner_on_kiosk_screens_too(disabled: TestClient) -> None:
    for path in ("/pointage", "/grand-ecran", "/connexion"):
        assert BANNER in disabled.get(path).text, path


def test_disabled_keeps_the_origin_check(disabled: TestClient) -> None:
    refused = disabled.post(
        "/operations", data={"code": "X1", "name": "X"}, headers={"Origin": "http://evil"}
    )
    assert refused.status_code == 403


def test_disabled_start_is_journaled(env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    monkeypatch.setenv("ATELIER_AUTH", "desactivee")
    app = _app(env)
    with app.state.session_factory() as db:
        kinds = db.scalars(select(Event.kind)).all()
    assert kinds.count("auth_disabled_start") == 1


def test_active_start_is_not_journaled(env: str) -> None:
    app = _app(env)
    with app.state.session_factory() as db:
        assert "auth_disabled_start" not in db.scalars(select(Event.kind)).all()


def test_disabled_on_empty_database_still_starts(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    monkeypatch.setenv("ATELIER_AUTH", "desactivee")
    create_app(database_url(tmp_path / "vide.db"), replan_check_seconds=None)


def test_capitalized_disabled_value_refuses_to_start(
    env: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    monkeypatch.setenv("ATELIER_AUTH", "Desactivee")
    with pytest.raises(SettingsError) as error:
        _app(env)
    assert str(error.value) == translate("fr", "auth.error.auth_unknown", value="Desactivee")


def test_empty_value_keeps_login_active(env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", DEMO_NOW)
    monkeypatch.setenv("ATELIER_AUTH", "")
    assert load_settings().auth_disabled is False
    app = _app(env)
    with TestClient(app) as c:
        define_owner_password(app)
        home = c.get("/", follow_redirects=False)
        assert home.status_code == 303
        assert home.headers["location"].startswith("/connexion")
