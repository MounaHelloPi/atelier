"""Adaptateur HTTP de la boutique, essayé contre le serveur factice du contrat 0.3.2.

Le serveur factice (`tools/boutique-mock`) suit la copie du contrat : ces tests sont le
test de contrat de l'atelier, lancés en CI avec les autres.
"""

from collections.abc import Iterator
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from mock_boutique.app import API_KEY
from mock_boutique.app import app as mock_app
from pydantic import ValidationError

from atelier.config import SettingsError, load_settings
from atelier.shop import (
    HttpShop,
    ShopRateLimitedError,
    ShopSkuNotFoundError,
    ShopUnavailableError,
    StockEntry,
    StockEntryConflictError,
)

SKU = "HOOD-MOL-BLEU-48"
AT = datetime(2026, 12, 1, 9, 0)  # UTC sans fuseau, comme en base


@pytest.fixture
def boutique() -> Iterator[TestClient]:
    client = TestClient(
        mock_app,
        base_url="http://boutique.test",
        headers={"Authorization": f"Bearer {API_KEY}"},
    )
    client.post("/_mock/reset")
    yield client
    client.post("/_mock/reset")


@pytest.fixture
def shop(boutique: TestClient) -> HttpShop:
    return HttpShop(boutique)


def _entry(batch_id: str = "e-1", qty: int = 4) -> StockEntry:
    return StockEntry(quantity=qty, batch_id=batch_id, entered_at=AT)


@pytest.mark.parametrize(
    ("sku", "status"),
    [(SKU, "PUBLIE"), ("PANT-CRE-NOIR-40", "BROUILLON"), ("VEST-MOL-NUIT-50", "ARCHIVE")],
)
def test_known_sku_is_accepted_whatever_the_article_status(
    shop: HttpShop, sku: str, status: str
) -> None:
    result = shop.check_sku(sku)
    assert result.exists is True and result.status == status


def test_unknown_sku_is_refused(shop: HttpShop) -> None:
    assert shop.check_sku("NOPE").exists is False


def test_stock_entry_then_replay_adds_nothing(shop: HttpShop, boutique: TestClient) -> None:
    assert shop.add_stock_entry(SKU, _entry()).applied is True
    # Date sans fuseau envoyée en UTC explicite : le rejeu est reconnu identique.
    assert shop.add_stock_entry(SKU, _entry()).applied is False
    assert boutique.get(f"/_mock/stock/{SKU}").json()["on_hand"] == 4


def test_same_batch_id_with_other_quantity_is_a_conflict(shop: HttpShop) -> None:
    shop.add_stock_entry(SKU, _entry())
    with pytest.raises(StockEntryConflictError):
        shop.add_stock_entry(SKU, _entry(qty=5))


def test_stock_entry_on_unknown_sku(shop: HttpShop) -> None:
    with pytest.raises(ShopSkuNotFoundError):
        shop.add_stock_entry("NOPE", _entry())


def test_rate_limited_gives_the_delay_and_stores_nothing(
    shop: HttpShop, boutique: TestClient
) -> None:
    boutique.post("/_mock/throttle", json={"count": 1, "retry_after": 7})
    with pytest.raises(ShopRateLimitedError) as err:
        shop.add_stock_entry(SKU, _entry())
    assert err.value.retry_after == 7
    assert isinstance(err.value, ShopUnavailableError)  # à rejouer, comme une panne
    assert boutique.get(f"/_mock/stock/{SKU}").json()["on_hand"] == 0
    assert shop.add_stock_entry(SKU, _entry()).applied is True


def test_rate_limited_on_check(shop: HttpShop, boutique: TestClient) -> None:
    boutique.post("/_mock/throttle", json={"count": 1, "retry_after": 3})
    with pytest.raises(ShopRateLimitedError):
        shop.check_sku(SKU)


def test_wrong_key_is_unavailable_not_unknown() -> None:
    client = TestClient(
        mock_app, base_url="http://boutique.test", headers={"Authorization": "Bearer faux"}
    )
    with pytest.raises(ShopUnavailableError):
        HttpShop(client).check_sku(SKU)


def test_network_error_is_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(refuse), base_url="http://boutique.test")
    with pytest.raises(ShopUnavailableError):
        HttpShop(client).add_stock_entry(SKU, _entry())


def test_unreadable_retry_after_gives_no_delay() -> None:
    def busy(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "soon"})

    client = httpx.Client(transport=httpx.MockTransport(busy), base_url="http://boutique.test")
    with pytest.raises(ShopRateLimitedError) as err:
        HttpShop(client).check_sku(SKU)
    assert err.value.retry_after is None


@pytest.mark.parametrize("blank", ["", " ", "  \t "])
def test_blank_batch_id_is_refused_before_sending(blank: str) -> None:
    with pytest.raises(ValidationError):
        StockEntry(quantity=1, batch_id=blank, entered_at=AT)


# Configuration -----------------------------------------------------------------------
def test_shop_url_without_key_refuses_to_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_SHOP_URL", "http://localhost:8081")
    monkeypatch.delenv("ATELIER_SHOP_API_KEY", raising=False)
    with pytest.raises(SettingsError):
        load_settings()


def test_shop_key_never_appears_in_settings_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATELIER_SHOP_URL", "http://localhost:8081")
    monkeypatch.setenv("ATELIER_SHOP_API_KEY", "cle-de-test-factice")
    settings = load_settings()
    assert settings.shop_api_key == "cle-de-test-factice"
    assert "cle-de-test-factice" not in repr(settings)
