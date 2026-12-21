"""Tâche 6.1 (ADR 0034 point 2) : garde par défaut « tout refusé sauf liste blanche »."""

import re
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from markupsafe import escape
from starlette.routing import Mount

from atelier import guards
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app


@pytest.fixture
def app() -> FastAPI:
    application = create_app("sqlite://", replan_check_seconds=None)
    create_all(application.state.engine)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


def _is_guarded(route: APIRoute) -> bool:
    return any(d.call is guards.require_owner for d in route.dependant.dependencies)


def test_every_route_is_guarded_or_whitelisted(app: FastAPI) -> None:
    missing = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if path in guards.PUBLIC_PATHS:
            continue
        if not (isinstance(route, APIRoute) and _is_guarded(route)):
            missing.append(path)
    assert missing == []


def test_whitelist_names_only_existing_routes(app: FastAPI) -> None:
    paths = {getattr(r, "path", "") for r in app.routes}
    # `/connexion` arrive avec la tâche 6.2b : seule absence tolérée d'ici là.
    absent = set(guards.PUBLIC_PATHS) - paths - guards.PLANNED_PUBLIC_PATHS
    assert absent == set()
    assert guards.PLANNED_PUBLIC_PATHS <= set(guards.PUBLIC_PATHS)
    assert guards.PLANNED_PUBLIC_PATHS.isdisjoint(paths)


def test_whitelist_is_the_adr_list() -> None:
    assert set(guards.PUBLIC_PATHS) == {
        "/pointage",
        "/grand-ecran",
        "/connexion",
        "/health",
        "/static",
    }


def test_static_is_a_mount(app: FastAPI) -> None:
    assert any(isinstance(r, Mount) and r.path == "/static" for r in app.routes)


def test_guard_is_inactive_until_task_6_2b(client: TestClient) -> None:
    assert guards.GUARD_ACTIVE is False
    assert client.get("/").status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"])
def test_automatic_documentation_is_off(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


def test_kiosk_pages_have_no_link_to_home(client: TestClient) -> None:
    for path in ("/pointage", "/grand-ecran"):
        assert 'href="/"' not in client.get(path).text


def test_board_links_to_login_and_punch_has_no_link(client: TestClient) -> None:
    board = client.get("/grand-ecran").text
    assert 'href="/connexion"' in board
    assert escape(translate("fr", "nav.owner_login")) in board
    punch = client.get("/pointage").text
    header = punch.split("<header", 1)[1].split("</header>", 1)[0]
    assert re.findall(r'href="([^"]*)"', header) == []
    assert 'href="/connexion"' not in punch
