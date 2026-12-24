import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import MissingTranslationError, load_catalog, translate
from atelier.main import create_app
from tests.database import database_url
from tests.owner import login_owner

TEMPLATES = Path(__file__).resolve().parent.parent / "src" / "atelier" / "templates"


@pytest.fixture
def client() -> TestClient:
    app = create_app(database_url=database_url())
    create_all(app.state.engine)
    return login_owner(TestClient(app))


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_route_returns_rfc7807_problem(client: TestClient) -> None:
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == 404
    assert body["title"] == translate("fr", "error.not_found")


def test_validation_error_has_no_raw_untranslated_text() -> None:
    app = create_app(database_url=database_url())
    create_all(app.state.engine)

    @app.get("/probe/{n}")
    def probe(n: int) -> int:
        return n

    response = login_owner(TestClient(app)).get("/probe/abc")
    assert response.status_code == 422
    body = response.json()
    assert body["title"] == translate("fr", "error.validation")
    assert "detail" not in body
    assert body["errors"] == [{"loc": ["path", "n"], "type": "int_parsing"}]


def test_importing_main_creates_no_app() -> None:
    import atelier.main

    assert not hasattr(atelier.main, "app")


def test_home_page_is_french_from_catalog(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert str(escape(translate("fr", "setup.title"))) in response.text


def test_missing_key_is_an_error() -> None:
    with pytest.raises(MissingTranslationError):
        translate("fr", "does.not.exist")


def test_templates_have_no_hardcoded_text() -> None:
    for tpl in TEMPLATES.rglob("*.html"):
        source = tpl.read_text(encoding="utf-8")
        stripped = re.sub(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", "", source, flags=re.S)
        stripped = re.sub(r"<[^>]*>", "", stripped)
        leftover = re.sub(r"\s", "", stripped)
        assert leftover == "", f"texte en dur dans {tpl.name}: {leftover!r}"


def test_template_keys_exist_in_catalog() -> None:
    catalog = load_catalog("fr")
    for tpl in TEMPLATES.rglob("*.html"):
        for key in re.findall(r"""t\(\s*["']([\w.]+)["']""", tpl.read_text(encoding="utf-8")):
            assert key in catalog, f"{key} absent du catalogue ({tpl.name})"
