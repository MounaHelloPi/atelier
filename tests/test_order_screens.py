from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import OrderStatus, ProductionOrder
from atelier.shop import FakeShop

FORM = {"content-type": "application/x-www-form-urlencoded"}


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(skus={"H-S": "active", "H-M": "archived"})


@pytest.fixture
def client(shop: FakeShop) -> Iterator[TestClient]:
    app = create_app(database_url="sqlite://", shop=shop)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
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
        "instructions=Coutures+doubles&operation_id=1&seconds=300&operation_id=2&seconds=120"
        "&operation_id=&seconds="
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


def test_full_entry_then_launch_freezes_copy(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    page = client.get("/articles/1/fiche").text
    assert "Coutures doubles" in page and 'value="300"' in page

    body = (
        "article_id=1&due_date=2027-01-10&urgent=on&sku=H-S&quantity=10&sku=H-M&quantity=5"
        "&sku=&quantity="
    )
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 303
    assert response.headers["location"] == "/ordres/1"

    assert client.post("/ordres/1/lancer", headers=FORM).status_code == 303
    client.post(
        "/articles/1/fiche", content="instructions=Autre&operation_id=2&seconds=9", headers=FORM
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
        "/ordres/1/etapes", content="instructions=x&operation_id=1&seconds=1", headers=FORM
    )
    assert refused.status_code == 422
    assert escape(translate("fr", "form.error.frozen")) in refused.text


def test_unknown_sku_is_shown_and_nothing_created(client: TestClient) -> None:
    _setup_article_with_sheet(client)
    body = "article_id=1&due_date=2027-01-10&sku=H-S&quantity=10&sku=NOPE&quantity=1"
    response = client.post("/ordres", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "form.error.unknown_sku", skus="NOPE")) in response.text
    assert 'value="NOPE"' in response.text
    with _session(client) as s:
        assert s.query(ProductionOrder).count() == 0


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
        "/articles/1/fiche", content="instructions=&operation_id=1&seconds=0", headers=FORM
    )
    assert zero.status_code == 422
    dup = client.post(
        "/articles/1/fiche",
        content="instructions=&operation_id=1&seconds=5&operation_id=1&seconds=5",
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


def test_duplicate_operation_code_refused(client: TestClient) -> None:
    client.post("/operations", content="code=ASM&name=A", headers=FORM)
    assert client.post("/operations", content="code=asm&name=B", headers=FORM).status_code == 422


def test_unknown_order_is_404(client: TestClient) -> None:
    assert client.get("/ordres/42").status_code == 404
