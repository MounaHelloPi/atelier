"""Tâche 6.1 (ADR 0034 point 2) : garde par défaut « tout refusé sauf liste blanche »."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import Mount

from atelier import guards
from atelier.db import create_all
from atelier.main import create_app
from tests.database import database_url
from tests.owner import define_owner_password


@pytest.fixture
def app() -> FastAPI:
    application = create_app(database_url(), replan_check_seconds=None)
    create_all(application.state.engine)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


def _is_guarded(route: APIRoute) -> bool:
    return any(d.call is guards.require_owner for d in route.dependant.dependencies)


def _declared(app: FastAPI) -> set[tuple[str, str]]:
    return {(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods}


def _unguarded_non_public(app: FastAPI) -> list[tuple[str, str]]:
    missing = []
    for route in app.routes:
        if isinstance(route, Mount) and route.path in guards.PUBLIC_MOUNTS:
            continue
        if not isinstance(route, APIRoute):
            missing.append(("", getattr(route, "path", "")))
            continue
        for method in sorted(route.methods):
            if (method, route.path) in guards.PUBLIC_ROUTES:
                continue
            if not _is_guarded(route):
                missing.append((method, route.path))
    return missing


def test_every_route_is_guarded_or_whitelisted(app: FastAPI) -> None:
    assert _unguarded_non_public(app) == []


def test_whitelist_names_only_existing_routes(app: FastAPI) -> None:
    assert guards.PUBLIC_ROUTES - _declared(app) == set()
    mounts = {r.path for r in app.routes if isinstance(r, Mount)}
    assert guards.PUBLIC_MOUNTS <= mounts


def test_whitelist_is_the_adr_list() -> None:
    assert guards.PUBLIC_ROUTES == {
        ("GET", "/pointage"),
        ("POST", "/pointage"),
        ("GET", "/grand-ecran"),
        ("GET", "/connexion"),
        ("POST", "/connexion"),
        ("GET", "/premiere-connexion"),
        ("POST", "/premiere-connexion"),
        ("GET", "/health"),
    }
    assert guards.PUBLIC_MOUNTS == {"/static"}


def test_post_added_on_a_public_get_path_is_not_public(app: FastAPI) -> None:
    """Une route voisine sur un chemin public n'hérite pas de la liste blanche."""

    def board_write() -> None:  # pragma: no cover - jamais appelée
        return None

    app.router.add_api_route("/grand-ecran", board_write, methods=["POST"])
    route = app.routes[-1]
    assert isinstance(route, APIRoute)
    route.dependant.dependencies.clear()  # simule une route sans la garde globale
    assert ("POST", "/grand-ecran") not in guards.PUBLIC_ROUTES
    assert ("POST", "/grand-ecran") in _unguarded_non_public(app)


def test_static_is_a_mount(app: FastAPI) -> None:
    assert any(isinstance(r, Mount) and r.path == "/static" for r in app.routes)


def test_guard_is_active(client: TestClient) -> None:
    assert not hasattr(guards, "GUARD_ACTIVE")
    assert not hasattr(guards, "PLANNED_PUBLIC_ROUTES")
    define_owner_password(client.app)  # type: ignore[arg-type]
    assert client.get("/", follow_redirects=False).status_code == 303


@pytest.mark.parametrize("path", ["/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"])
def test_automatic_documentation_is_off(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


def test_kiosk_pages_have_no_link_to_home(client: TestClient) -> None:
    define_owner_password(client.app)  # type: ignore[arg-type]
    for path in ("/pointage", "/grand-ecran"):
        assert 'href="/"' not in client.get(path).text
