from collections.abc import Iterator
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Article, Operation, OrderStatus, ProductionOrder
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
NOW = datetime(2027, 1, 4, 8, 0)  # UTC sans fuseau : lundi 4 janvier 2027, 9 h à l'atelier


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(skus={"H-S": "active", "H-M": "archived"})


@pytest.fixture
def client(shop: FakeShop) -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), shop=shop, clock=lambda: NOW)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _session(client: TestClient) -> Session:
    return client.app_state.session_factory()  # type: ignore[attr-defined,no-any-return]


def _setup_article_with_sheet(client: TestClient) -> None:
    assert (
        client.post("/operations", content="code=asm&name=Assemblage", headers=FORM).status_code
        == 303
    )
    assert (
        client.post("/operations", content="code=FIN&name=Finition", headers=FORM).status_code
        == 303
    )
    assert (
        client.post("/articles", content="name=Hoodie", headers=FORM).headers["location"]
        == "/articles/1/fiche"
    )
    body = (
        "instructions=Coutures+doubles&operation_id=1&minutes=5&operation_id=2&minutes=2"
        "&operation_id=&minutes="
    )
    assert client.post("/articles/1/fiche", content=body, headers=FORM).status_code == 303


def test_screens_are_reachable_and_translated(client: TestClient) -> None:
    for url, key in [
        ("/operations", "operations.title"),
        ("/articles", "articles.title"),
        ("/ordres", "orders.title"),
    ]:
        response = client.get(url)
        assert response.status_code == 200
        assert translate("fr", key) in response.text


def test_add_a_step_button_feeds_the_list_of_steps(client: TestClient) -> None:
    """Le script pose une ligne par clic ; sans lui, les lignes vides s'envoient quand même."""
    _setup_article_with_sheet(client)
    page = client.get("/articles/1/fiche").text
    listed, spare = page.split('data-adds-to="sheet-steps"')
    assert 'id="sheet-steps"' in listed
    assert spare.split("</details>")[0].count('name="operation_id"') >= 1

    body = "instructions=&operation_id=1&minutes=5&operation_id=2&minutes=2&operation_id=&minutes="
    assert client.post("/articles/1/fiche", content=body, headers=FORM).status_code == 303
    assert client.get("/articles/1/fiche").text.split("<details")[0].count(" selected") == 2


def test_full_entry_then_launch_freezes_copy(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    page = client.get("/articles/1/fiche").text
    assert "Coutures doubles" in page and 'value="5"' in page

    body = (
        "article_id=1&due_date=2027-01-10&urgent=on&sku=H-S&quantity=10&sku=H-M&quantity=5"
        "&sku=&quantity="
    )
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 303
    assert response.headers["location"] == "/ordres/1"

    assert client.post("/ordres/1/lancer", headers=FORM).status_code == 303
    client.post(
        "/articles/1/fiche", content="instructions=Autre&operation_id=2&minutes=0,15", headers=FORM
    )
    with _session(client) as s:
        order = s.get(ProductionOrder, 1)
        assert order is not None
        assert order.status is OrderStatus.LAUNCHED
        assert order.urgent is True
        assert [st.estimated_seconds_per_piece for st in order.steps] == [300, 120]
    page = client.get("/ordres/1").text
    assert escape(translate("fr", "order.copy_frozen")) in page

    refused = client.post(
        "/ordres/1/etapes", content="instructions=x&operation_id=1&minutes=1", headers=FORM
    )
    assert refused.status_code == 422
    assert escape(translate("fr", "form.error.frozen")) in refused.text


def test_unknown_sku_is_shown_and_nothing_created(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    body = "article_id=1&due_date=2027-01-10&sku=H-S&quantity=10&sku=NOPE&quantity=1"
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.unknown_reference", skus="NOPE")) in response.text
    assert 'value="NOPE"' in response.text
    with _session(client) as s:
        assert s.query(ProductionOrder).count() == 0


def test_past_due_date_is_refused_like_in_the_chat(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    body = "article_id=1&due_date=2027-01-03&sku=H-S&quantity=10"
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.past_due")) in response.text
    assert 'value="2027-01-03"' in response.text  # la saisie reste
    with _session(client) as s:
        assert s.query(ProductionOrder).count() == 0


def test_due_date_today_is_accepted(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    body = "article_id=1&due_date=2027-01-04&sku=H-S&quantity=10"
    assert client.post("/ordres", content=body, headers=FORM).status_code == 303


def test_shop_down_is_explained(client: TestClient, shop: FakeShop) -> None:
    _setup_article_with_sheet(client)
    shop.available = False
    body = "article_id=1&due_date=2027-01-10&sku=H-S&quantity=10"
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.shop_unavailable")) in response.text


@pytest.mark.parametrize(
    "body",
    [
        "article_id=1&due_date=2027-01-10&sku=H-S&quantity=0",
        "article_id=1&due_date=2027-01-10&sku=H-S&quantity=abc",
        "article_id=1&due_date=&sku=H-S&quantity=1",
        "article_id=99&due_date=2027-01-10&sku=H-S&quantity=1",
        "article_id=1&due_date=2027-01-10&sku=H-S&quantity=1&sku=H-S&quantity=2",
    ],
)
def test_invalid_order_forms_are_refused(client: TestClient, body: str) -> None:
    _setup_article_with_sheet(client)
    assert client.post("/ordres", content=body, headers=FORM).status_code == 422


def test_sheet_refuses_zero_estimate_and_duplicate(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    zero = client.post(
        "/articles/1/fiche", content="instructions=&operation_id=1&minutes=0", headers=FORM
    )
    assert zero.status_code == 422
    dup = client.post(
        "/articles/1/fiche",
        content="instructions=&operation_id=1&minutes=5&operation_id=1&minutes=5",
        headers=FORM,
    )
    assert dup.status_code == 422


def test_order_without_steps_cannot_launch(client: TestClient) -> None:
    client.post("/articles", content="name=Nu", headers=FORM)
    client.post(
        "/ordres", content="article_id=1&due_date=2027-01-10&sku=H-S&quantity=1", headers=FORM
    )
    response = client.post("/ordres/1/lancer", headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.launch")) in response.text


def _names(client: TestClient, model: type[Article] | type[Operation]) -> list[str]:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        return [row.name for row in s.query(model).order_by(model.id)]


def test_operation_needs_only_a_name(client: TestClient) -> None:
    assert 'name="code"' not in client.get("/operations").text
    client.post("/operations", content="name=Surjet", headers=FORM)
    again = client.post("/operations", content="name=+surjet", headers=FORM)
    assert again.status_code == 422
    assert escape(translate("fr", "form.error.operation_known", name="Surjet")) in again.text
    assert 'value="surjet"' in again.text  # la saisie reste
    assert client.post("/operations", content="name=+,+", headers=FORM).status_code == 422
    client.post("/operations", content="name=Repassage%2C+Boutons", headers=FORM)
    assert _names(client, Operation) == ["Surjet", "Repassage", "Boutons"]


def test_two_operations_are_added_together_or_not_at_all(client: TestClient) -> None:
    client.post("/operations", content="name=Boutons", headers=FORM)
    response = client.post("/operations", content="name=Repassage%2C+boutons", headers=FORM)
    assert response.status_code == 422
    assert _names(client, Operation) == ["Boutons"]


@pytest.mark.parametrize("url", ["/articles", "/ordres/nouveau/articles"])
def test_article_already_known_is_refused(client: TestClient, url: str) -> None:
    client.post("/articles", content="name=Robe+%C3%A9t%C3%A9", headers=FORM)
    response = client.post(url, content="name=robe+ete", headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.article_known", name="Robe été")) in response.text
    assert _names(client, Article) == ["Robe été"]


def test_order_steps_use_the_sheet_rows(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    client.post(
        "/ordres", content="article_id=1&due_date=2027-01-10&sku=H-S&quantity=1", headers=FORM
    )
    page = client.get("/ordres/1").text
    listed, spare = page.split('data-adds-to="sheet-steps"')
    assert listed.count('name="operation_id"') == 2 and 'data-step="1"' in listed
    assert 'name="operation_id"' in spare
    # Un travail courant encore jamais utilisé se choisit aussi.
    body = "instructions=&operation_id=1&minutes=5&operation_id=work.embroidery&minutes=4"
    assert client.post("/ordres/1/etapes", content=body, headers=FORM).status_code == 303
    assert translate("fr", "work.embroidery") in _names(client, Operation)


def test_whole_order_line_opens_the_order(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    client.post(
        "/ordres", content="article_id=1&due_date=2027-01-10&sku=H-S&quantity=1", headers=FORM
    )
    assert '<tr class="whole-link"><td><a href="/ordres/1"' in client.get("/ordres").text


def test_unknown_order_is_404(client: TestClient) -> None:
    assert client.get("/ordres/42").status_code == 404


def test_order_steps_form_errors(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    client.post(
        "/ordres", content="article_id=1&due_date=2027-01-10&sku=H-S&quantity=1", headers=FORM
    )
    not_int = client.post(
        "/ordres/1/etapes", content="instructions=&operation_id=1&minutes=abc", headers=FORM
    )
    assert not_int.status_code == 422
    assert escape(translate("fr", "form.error.number")) in not_int.text
    unbalanced = client.post(
        "/ordres/1/etapes",
        content="instructions=&operation_id=1&operation_id=2&minutes=5",
        headers=FORM,
    )
    assert unbalanced.status_code == 422
    assert escape(translate("fr", "form.error.rows")) in unbalanced.text


def test_unreadable_form_is_refused_without_500(client: TestClient) -> None:
    response = client.post("/operations", content=b"code=\xff\xfe&name=x", headers=FORM)
    assert response.status_code == 422


def test_operation_added_at_the_same_time_is_a_form_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def taken(*_args: object, **_kw: object) -> None:
        raise IntegrityError("insert", None, Exception("unique"))

    monkeypatch.setattr("atelier.web_orders.ensure_operation", taken)
    response = client.post("/operations", content="name=Surjet", headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.operation_known", name="Surjet")) in response.text


def test_demo_skus_setting_feeds_the_default_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_SHOP_SKUS", "DEMO-1, DEMO-2")
    app = create_app(database_url=database_url())
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.post("/articles", content="name=Demo", headers=FORM)
        ok = c.post(
            "/ordres",
            content="article_id=1&due_date=2027-01-10&sku=DEMO-2&quantity=3",
            headers=FORM,
        )
        assert ok.status_code == 303


def test_times_are_typed_and_shown_in_minutes(client: TestClient) -> None:
    """Recette, point 7 : minutes partout, virgule acceptée ; stockées en secondes."""
    _setup_article_with_sheet(client)
    body = "instructions=&operation_id=1&minutes=1,5&operation_id=2&minutes=15"
    assert client.post("/articles/1/fiche", content=body, headers=FORM).status_code == 303
    page = client.get("/articles/1/fiche").text
    assert 'value="1,5"' in page and 'value="15"' in page
    order = "article_id=1&due_date=2027-01-10&sku=H-S&quantity=10"
    client.post("/ordres", content=order, headers=FORM)
    client.post("/ordres/1/lancer", headers=FORM)
    page = client.get("/ordres/1").text
    assert escape(translate("fr", "steps.minutes_value", minutes="1,5")) in page
    with _session(client) as s:
        order_row = s.get(ProductionOrder, 1)
        assert [st.estimated_seconds_per_piece for st in order_row.steps] == [90, 900]


def test_dates_are_written_one_way_and_today_stands_out(client: TestClient) -> None:
    """Recette, point 9 : jj/mm/aaaa partout ; l'échéance du jour est signalée."""
    _setup_article_with_sheet(client)
    for due in ("2027-01-04", "2027-01-20"):
        body = f"article_id=1&due_date={due}&sku=H-S&quantity=10"
        assert client.post("/ordres", content=body, headers=FORM).status_code == 303
    today = escape(translate("fr", "orders.due_today"))
    listing = client.get("/ordres").text
    assert "04/01/2027" in listing and "20/01/2027" in listing and "2027-01-20" not in listing
    assert listing.count(today) == 1
    assert today in client.get("/ordres/1").text
    assert today not in client.get("/ordres/2").text


# Entrée « Commandes » du menu ------------------------------------------------------------
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("/journee/nouvelle-commande", "/ordres/nouveau"),
        ("/journee/urgence", "/ordres/urgence"),
        ("/journee/equipe", "/ouvrieres"),
        ("/journee/commandes", "/ordres"),
        ("/journee/plan", "/plan"),
        ("/journee/articles/1", "/ordres/nouveau/articles/1"),
    ],
)
def test_old_order_addresses_still_open(client: TestClient, old: str, new: str) -> None:
    answer = client.get(old, follow_redirects=False)
    assert (answer.status_code, answer.headers["location"]) == (303, new)


def test_orders_list_starts_an_order(client: TestClient) -> None:
    assert 'class="action" href="/ordres/nouveau"' in client.get("/ordres").text


def _draft(client: TestClient, quantity: int = 10) -> None:
    _setup_article_with_sheet(client)
    body = f"article_id=1&due_date=2027-01-10&sku=H-S&quantity={quantity}"
    assert client.post("/ordres", content=body, headers=FORM).status_code == 303


def test_launch_is_in_plain_sight_and_keeps_what_is_typed(client: TestClient) -> None:
    _draft(client)
    page = client.get("/ordres/1").text
    launch = page.index('formaction="/ordres/1/lancer"')
    assert launch < page.index('<form id="etapes"')  # en haut, pas replié
    # Entrée au clavier prend le premier bouton du formulaire : « Enregistrer », pas « Lancer ».
    assert page.index('<button type="submit" form="etapes" hidden>') < launch

    body = "instructions=Attention+au+zip&operation_id=1&minutes=9&operation_id=&minutes="
    response = client.post("/ordres/1/lancer", content=body, headers=FORM)
    assert response.headers["location"] == "/a-faire?commande=1"
    with _session(client) as s:
        order = s.get(ProductionOrder, 1)
        assert order is not None and order.status is OrderStatus.LAUNCHED
        assert order.instructions == "Attention au zip"
        assert [st.estimated_seconds_per_piece for st in order.steps] == [540]


def test_refused_launch_changes_nothing_and_keeps_the_form(client: TestClient) -> None:
    _draft(client)
    body = "instructions=Zip&operation_id=1&minutes=abc"
    response = client.post("/ordres/1/lancer", content=body, headers=FORM)
    assert response.status_code == 422
    assert 'value="abc"' in response.text and ">Zip</textarea>" in response.text
    with _session(client) as s:
        order = s.get(ProductionOrder, 1)
        assert order is not None and order.status is OrderStatus.DRAFT
        assert len(order.steps) == 2


def test_a_big_draft_is_launched_only_once_confirmed(client: TestClient) -> None:
    _draft(client, 500)
    refused = client.post("/ordres/1/lancer", headers=FORM)
    assert refused.status_code == 422
    assert escape(translate("fr", "form.error.many", count=500)) in refused.text
    assert client.post("/ordres/1/lancer", content="many=500", headers=FORM).status_code == 303


@pytest.mark.parametrize("quantity", ["10001", "99999999999"])
def test_a_quantity_no_cut_can_hold_is_refused_with_a_message(
    client: TestClient, quantity: str
) -> None:
    _setup_article_with_sheet(client)
    body = f"article_id=1&due_date=2027-01-10&sku=H-S&quantity={quantity}"
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.too_many", max=10_000)) in response.text
