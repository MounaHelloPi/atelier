import re
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Card, CardKind, CardStatus, OrderStatus, ProductionOrder
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 1, 4, 8, 0)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def client(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ATELIER_DEFAULT_BATCH_SIZE", "10")
    app = create_app(database_url=database_url(), shop=FakeShop({"H-S": "active"}), clock=clock)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _post(client: TestClient, url: str, body: str) -> int:
    return client.post(url, content=body, headers=FORM).status_code


def _lots(page: str) -> list[int]:
    """Pièces de chaque lot montré à l'écran."""
    return [int(n) for n in re.findall(r"<b>Lot \d+</b> <span class=\"soft\">(\d+) pièces", page)]


def _launched_order_with_cutting_card(client: TestClient, clock: Clock) -> int:
    assert _post(client, "/operations", "code=ASM&name=Assemblage") == 303
    assert _post(client, "/operations", "code=FIN&name=Finition") == 303
    assert _post(client, "/articles", "name=Hoodie") == 303
    sheet = "instructions=&operation_id=1&minutes=1&operation_id=2&minutes=0,5"
    assert _post(client, "/articles/1/fiche", sheet) == 303
    order = "article_id=1&due_date=2027-01-10&sku=H-S&quantity=25"
    assert _post(client, "/ordres", order) == 303
    assert _post(client, "/ordres/1/lancer", "") == 303
    assert _post(client, "/ouvrieres", "code=C01&first_name=Prénom") == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        card = s.query(Card).filter_by(kind=CardKind.CUTTING).one()
        card_id = card.id
    assert _post(client, "/pointage", "code=C01&action=arrival") == 200
    assert _post(client, "/pointage", f"code=C01&action=card_start&card={card_id}") == 200
    return card_id


def test_cutting_page_waits_for_the_end_of_the_cut(client: TestClient, clock: Clock) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    page = client.get("/ordres/1/coupe").text
    assert escape(translate("fr", "cut.wait_end")) in page
    assert _post(client, f"/ordres/1/coupe/{card_id}", "cut_quantity=24&batch_sizes=") == 422


def test_cut_with_default_then_adjusted_batches(client: TestClient, clock: Clock) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    clock.now += timedelta(minutes=40)
    assert _post(client, "/pointage", f"code=C01&action=card_end&card={card_id}") == 200

    page = client.get("/ordres/1/coupe").text
    assert _lots(page) == [10, 10, 5]

    assert _post(client, f"/ordres/1/coupe/{card_id}", "cut_quantity=24&batch_sizes=") == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        batches = s.query(Card).filter_by(kind=CardKind.BATCH).all()
        assert sorted(b.quantity for b in batches) == [4, 4, 10, 10, 10, 10]
        order = s.get(ProductionOrder, 1)
        assert order is not None and order.status is OrderStatus.IN_PRODUCTION

    body = "cut_quantity=24&batch_sizes=12%2C+12"
    assert _post(client, f"/ordres/1/coupe/{card_id}", body) == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        sizes = sorted(b.quantity for b in s.query(Card).filter_by(kind=CardKind.BATCH))
        assert sizes == [12, 12, 12, 12]
    page = client.get(f"/ordres/1/coupe?prets={card_id}").text
    assert _lots(page) == [12, 12]
    assert escape(translate("fr", "cut.created", count=2)) in page


def test_lots_are_shown_before_being_made(client: TestClient, clock: Clock) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    clock.now += timedelta(minutes=40)
    _post(client, "/pointage", f"code=C01&action=card_end&card={card_id}")
    url = f"/ordres/1/coupe/{card_id}/apercu"
    page = client.get(f"{url}?cut_quantity=23&batch_size=15&batch_sizes=").text
    assert _lots(page) == [15, 8]
    assert escape(translate("fr", "cut.gap_less", count=2)) in page  # 25 commandées
    page = client.get(f"{url}?cut_quantity=25&batch_size=autre&batch_sizes=20+5").text
    assert _lots(page) == [20, 5] and 'class="alert"' not in page
    for wrong in ("cut_quantity=25&batch_size=autre&batch_sizes=20", "cut_quantity=99999999"):
        page = client.get(f"{url}?{wrong}").text
        assert _lots(page) == [] and 'class="alert"' in page
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Card).filter_by(kind=CardKind.BATCH).count() == 0  # rien n'est créé

    assert _post(client, f"/ordres/1/coupe/{card_id}", "cut_quantity=23&batch_size=15") == 303
    assert _lots(client.get("/ordres/1/coupe").text) == [15, 8]


def test_started_lots_cannot_be_made_again(client: TestClient, clock: Clock) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    clock.now += timedelta(minutes=40)
    _post(client, "/pointage", f"code=C01&action=card_end&card={card_id}")
    _post(client, f"/ordres/1/coupe/{card_id}", "cut_quantity=25&batch_size=10")
    assert f'action="/ordres/1/coupe/{card_id}"' in client.get("/ordres/1/coupe").text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        s.query(Card).filter_by(kind=CardKind.BATCH).first().status = CardStatus.IN_PROGRESS
        s.commit()
    assert f'action="/ordres/1/coupe/{card_id}"' not in client.get("/ordres/1/coupe").text


@pytest.mark.parametrize(
    ("body", "key"),
    [
        ("cut_quantity=24&batch_sizes=10+0", "cut.error.batch_sizes"),
        ("cut_quantity=24&batch_sizes=dix", "cut.error.batch_sizes"),
        ("cut_quantity=abc&batch_sizes=", "cut.error.quantity"),
        ("cut_quantity=-2&batch_sizes=", "cut.error.quantity"),
        ("cut_quantity=0&batch_sizes=", "cut.error.quantity"),
        ("cut_quantity=%C2%B2&batch_sizes=", "cut.error.quantity"),
        ("cut_quantity=24&batch_sizes=a+b", "cut.error.batch_sizes"),
    ],
)
def test_bad_cut_forms_show_catalog_messages(
    client: TestClient, clock: Clock, body: str, key: str
) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    clock.now += timedelta(minutes=40)
    _post(client, "/pointage", f"code=C01&action=card_end&card={card_id}")
    response = client.post(f"/ordres/1/coupe/{card_id}", content=body, headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", key)) in response.text


@pytest.mark.parametrize(
    ("sizes", "key", "total", "gap"),
    [("10+10", "cut.error.lots_short", 20, 4), ("10+20", "cut.error.lots_over", 30, 6)],
)
def test_wrong_total_of_lots_says_by_how_many(
    client: TestClient, clock: Clock, sizes: str, key: str, total: int, gap: int
) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    clock.now += timedelta(minutes=40)
    _post(client, "/pointage", f"code=C01&action=card_end&card={card_id}")
    message = escape(translate("fr", key, total=total, quantity=24, gap=gap))
    body = f"cut_quantity=24&batch_size=autre&batch_sizes={sizes}"
    url = f"/ordres/1/coupe/{card_id}"
    assert message in client.post(url, content=body, headers=FORM).text
    assert message in client.get(f"{url}/apercu?{body}").text


def test_unknown_order_or_card_is_404(client: TestClient, clock: Clock) -> None:
    card_id = _launched_order_with_cutting_card(client, clock)
    assert client.get("/ordres/9/coupe").status_code == 404
    assert _post(client, "/ordres/1/coupe/999", "cut_quantity=1") == 404
    assert _post(client, f"/ordres/9/coupe/{card_id}", "cut_quantity=1") == 404


def test_default_batch_size_setting_is_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    from atelier.config import SettingsError, load_settings

    monkeypatch.setenv("ATELIER_DEFAULT_BATCH_SIZE", "0")
    with pytest.raises(SettingsError):
        load_settings()
    monkeypatch.setenv("ATELIER_DEFAULT_BATCH_SIZE", "15")
    assert load_settings().default_batch_size == 15


def test_default_batch_size_from_environment_is_used_on_screen(
    clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATELIER_DEFAULT_BATCH_SIZE", "8")
    app = create_app(database_url=database_url(), shop=FakeShop({"H-S": "active"}), clock=clock)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        card_id = _launched_order_with_cutting_card(c, clock)
        clock.now += timedelta(minutes=40)
        _post(c, "/pointage", f"code=C01&action=card_end&card={card_id}")
        assert _lots(c.get("/ordres/1/coupe").text) == [8, 8, 8, 1]
