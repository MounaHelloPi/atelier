"""Mise en forme (tâche 1.10) : une feuille de style servie depuis le dépôt, mise en page
commune, écrans de poste (pointage, grand écran) sans menu."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from tests.database import database_url
from tests.owner import login_owner

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "src" / "atelier" / "templates"
STATIC = ROOT / "src" / "atelier" / "static"
STYLESHEET = '<link rel="stylesheet" href="/static/atelier.css?v='
OWNER_PAGES = [
    "/",
    "/a-faire",
    "/envois",
    "/journee/nouvelle-commande",
    "/journee/plan",
    "/operations",
    "/articles",
    "/ordres",
    "/ouvrieres",
    "/planifier",
    "/plan",
    "/plan/manuel",
    "/assistant",
    "/plus",
]
KIOSK_PAGES = ["/pointage", "/grand-ecran"]
MENU = ["/", "/a-faire", "/planifier", "/assistant", "/plus"]
# Tout ce que le menu ne montre plus reste à un clic, sous « Plus ».
MORE = [
    "/envois",
    "/articles",
    "/operations",
    "/ouvrieres",
    "/machines",
    "/parametres",
    "/grand-ecran",
    "/pointage",
]


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url())
    create_all(app.state.engine)
    with TestClient(app) as c:
        login_owner(c)
        yield c


def test_stylesheet_is_served_from_the_repository(client: TestClient) -> None:
    response = client.get("/static/atelier.css")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")
    css = response.text
    # Aucune ressource extérieure : ni @import, ni police ou image chargée ailleurs.
    assert "@import" not in css
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css)


def test_font_is_served_from_the_repository(client: TestClient) -> None:
    css = client.get("/static/atelier.css").text
    font = re.search(r'url\("(/static/roboto[^"]+\.woff2)"\)', css)
    assert font
    response = client.get(font.group(1))
    assert response.status_code == 200
    assert response.content.startswith(b"wOF2")
    assert "SIL Open Font License" in client.get("/static/roboto-LICENSE.txt").text


def test_stylesheet_address_changes_with_the_file(client: TestClient) -> None:
    # Sinon le navigateur garde l'ancien style en mémoire après une mise à jour.
    version = int(max((STATIC / name).stat().st_mtime for name in ("atelier.css", "atelier.js")))
    assert f"{STYLESHEET}{version}" in client.get("/").text


def test_every_page_template_extends_the_common_layout() -> None:
    for tpl in TEMPLATES.glob("*.html"):
        if tpl.name.startswith("_") or tpl.name == "base.html":
            continue
        assert tpl.read_text(encoding="utf-8").startswith('{% extends "base.html" %}'), tpl.name


@pytest.mark.parametrize("path", OWNER_PAGES)
def test_owner_pages_have_header_menu_and_stylesheet(client: TestClient, path: str) -> None:
    page = client.get(path).text
    assert STYLESHEET in page
    assert "<header" in page and "<main" in page
    menu = page.split("<nav", 1)[1].split("</nav>", 1)[0]
    for link in MENU:
        assert f'href="{link}"' in menu, link


@pytest.mark.parametrize(
    ("path", "link", "state"),
    [
        ("/", "/", "page"),
        ("/a-faire", "/a-faire", "page"),
        ("/ordres", "/a-faire", "true"),
        ("/journee/commandes", "/a-faire", "true"),
        ("/plan", "/planifier", "true"),
        ("/plan/manuel", "/planifier", "true"),
        ("/journee/plan", "/planifier", "true"),
        ("/assistant", "/assistant", "page"),
        ("/plus", "/plus", "page"),
        ("/machines", "/plus", "true"),
        ("/journee/equipe", "/plus", "true"),
    ],
)
def test_menu_shows_where_we_are(client: TestClient, path: str, link: str, state: str) -> None:
    menu = client.get(path).text.split("<nav", 1)[1].split("</nav>", 1)[0]
    current = re.findall(r'<a href="([^"]*)" aria-current="(\w+)"', menu)
    assert current == [(link, state)]


def test_menu_has_five_entries(client: TestClient) -> None:
    menu = client.get("/").text.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert re.findall(r'href="([^"]*)"', menu) == MENU


def test_more_lists_every_other_screen(client: TestClient) -> None:
    main = client.get("/plus").text.split("<main", 1)[1].split("</main>", 1)[0]
    assert sorted(re.findall(r'href="([^"]*)"', main)) == sorted(MORE)
    assert 'action="/deconnexion"' in main


@pytest.mark.parametrize("path", KIOSK_PAGES)
def test_kiosk_pages_have_no_owner_menu(client: TestClient, path: str) -> None:
    page = client.get(path).text
    assert STYLESHEET in page
    assert 'class="kiosk' in page
    assert "<nav" not in page
    assert 'href="/plan"' not in page and 'href="/ordres"' not in page


def test_board_links_to_owner_login_only(client: TestClient) -> None:
    header = client.get("/grand-ecran").text.split("<header", 1)[1].split("</header>", 1)[0]
    assert re.findall(r'href="([^"]*)"', header) == ["/connexion"]
    assert escape(translate("fr", "nav.owner_login")) in header


def test_punch_tablet_has_no_link_to_the_owner_screens(client: TestClient) -> None:
    """Recette, point 10 : une ouvrière ne tombe pas sur les écrans de la propriétaire."""
    page = client.get("/pointage").text
    header = page.split("<header", 1)[1].split("</header>", 1)[0]
    assert re.findall(r'href="([^"]*)"', header) == []
    assert escape(translate("fr", "nav.owner_login")) not in page
    assert 'href="/connexion"' not in page


def test_error_messages_are_visible(client: TestClient) -> None:
    response = client.post(
        "/pointage",
        content="code=INCONNU&action=arrival",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 422
    assert 'role="alert" class="error"' in response.text
    css = client.get("/static/atelier.css").text
    assert re.search(r"\.error\s*[,{]", css)
    assert re.search(r"\[role=.?status.?\]", css)


def test_punch_screen_uses_large_touch_targets(client: TestClient) -> None:
    page = client.get("/pointage").text
    assert 'class="punch-actions"' in page
    css = client.get("/static/atelier.css").text
    assert ".punch-actions" in css and ".kiosk" in css


def test_stylesheet_is_packaged() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"static/*"' in pyproject


@pytest.mark.parametrize("url", ["/", "/a-faire", "/planifier", "/plan", "/ouvrieres"])
def test_assistant_opens_from_every_screen(client: TestClient, url: str) -> None:
    """Tâche 8.6 : fermé au départ (`popover`), ouvert par le menu ; sans script, le lien mène à
    la page de l'assistant."""
    page = client.get(url).text
    assert '<aside id="assistant" class="chat-side" popover="manual"' in page
    assert re.search(r'<a href="/assistant" class="chat-fab" data-opens="assistant"', page)
    assert '<a class="action quiet" href="/assistant">' in page  # « Agrandir »
    assert not re.search(r'<li><a href="/assistant"[^>]* data-opens', page)  # le menu y mène
    assert page.count('id="chat"') == 1


@pytest.mark.parametrize("url", ["/assistant", "/pointage", "/grand-ecran"])
def test_no_panel_where_it_makes_no_sense(client: TestClient, url: str) -> None:
    assert 'id="assistant"' not in client.get(url).text


def test_more_only_leads_to_screens_missing_from_the_menu(client: TestClient) -> None:
    """Retour d'essai du 24 décembre : aucune rubrique de « Plus » ne double le menu."""
    page = client.get("/plus").text.split("<main", 1)[1].split("</main>", 1)[0]
    links = re.findall(r'href="([^"]+)"', page)
    assert links and len(links) == len(set(links))
    for url in links:
        answer = client.get(url)
        assert answer.url.path == url, url  # ne renvoie pas ailleurs
        if 'id="menu"' in answer.text:
            assert re.search(r'href="/plus" aria-current="true"', answer.text), url


def test_assistant_composer_sends_with_an_arrow_and_enter(client: TestClient) -> None:
    for path in ("/", "/assistant"):
        page = client.get(path).text
        composer = page.split('class="chat-compose"', 1)[1].split("</form>", 1)[0]
        assert f'aria-label="{translate("fr", "chat.send")}"' in composer
        assert '<svg class="icon"' in composer
        assert str(escape(translate("fr", "incident.reminder"))) not in page
    script = (STATIC / "atelier.js").read_text(encoding="utf-8")
    assert ".chat-compose textarea" in script
    assert "event.shiftKey" in script
