"""Écran de l'ordre (tâche 4.1) : « des pièces abîmées ? » avant l'envoi."""

from collections.abc import Iterator
from urllib.parse import urlencode

import pytest
from httpx import Response
from markupsafe import escape

from atelier.i18n import translate
from atelier.models import OrderStatus, ProductionOrder
from tests.test_delivery import L, M
from tests.test_delivery_screens import FORM, Screen


@pytest.fixture
def screen() -> Iterator[Screen]:
    sc = Screen()
    with sc.client:
        yield sc


def post(screen: Screen, sku: str, rework: str, scrap: str, ready: str = "12") -> Response:
    with screen.app.state.session_factory() as s:
        order = s.get(ProductionOrder, screen.order_id)
        variant = next(line.variant_id for line in order.lines if line.variant.sku == sku)
    body = urlencode({"variant_id": variant, "ready": ready, "rework": rework, "scrap": scrap})
    return screen.client.post(
        f"/ordres/{screen.order_id}/pieces-abimees", content=body, headers=FORM
    )


def has(page: str, key: str, **params: object) -> bool:
    return escape(translate("fr", key, **params)) in page


def test_the_question_comes_before_the_shipment_button(screen: Screen) -> None:
    page = screen.page()
    question = page.index(str(escape(translate("fr", "quality.question"))))
    assert question < page.index(f'action="/ordres/{screen.order_id}/envois"')


def test_shipment_button_is_hidden_while_counting(screen: Screen) -> None:
    """Sinon des nombres tapés mais pas enregistrés seraient perdus, et les pièces envoyées."""
    css = screen.client.get("/static/atelier.css").text
    assert ".defects[open] ~ :is(.confirm-send, .ship-choice) { display: none; }" in css
    after = screen.page().split('class="fallback defects"')[1].split("</details>")[1]
    assert after.strip().startswith('<details class="send confirm-send">')
    assert f'action="/ordres/{screen.order_id}/envois"' in after


def test_shipping_asks_before_sending(screen: Screen) -> None:
    """Un envoi ne s'annule pas : le premier clic ouvre la question, sans rien envoyer."""
    for page in (screen.page(), screen.client.get("/envois").text):
        first, question = page.split('<details class="send confirm-send">')[1].split(
            "</summary>", 1
        )
        assert "<form" not in first and "<button" not in first
        assert has(question, "shipment.confirm_help")
        assert has(question, "shipment.confirm", quantity=12)


def test_noted_pieces_are_shown_and_not_shipped(screen: Screen) -> None:
    assert post(screen, M, "2", "1").status_code == 303
    page = screen.page()
    assert has(page, "quality.title") and has(page, "quality.scrap_note", count=1)
    screen.ship()
    assert screen.shop.stock == {M: 9}


def test_empty_boxes_count_as_zero(screen: Screen) -> None:
    assert post(screen, M, "", "1").status_code == 303


@pytest.mark.parametrize(
    ("rework", "scrap", "key"),
    [
        ("x", "", "quality.error.quantity"),
        ("", "", "quality.error.empty"),
        ("9", "9", "quality.error.too_many"),
    ],
)
def test_error_is_explained_and_typed_values_are_kept(
    screen: Screen, rework: str, scrap: str, key: str
) -> None:
    response = post(screen, M, rework, scrap)
    assert response.status_code == 422
    assert has(response.text, key)
    assert f'name="rework" type="number" min="0" inputmode="numeric" value="{rework}"' in (
        response.text
    )


def test_no_form_when_nothing_is_ready(screen: Screen) -> None:
    screen.ship()
    assert "/pieces-abimees" not in screen.page()


def test_scrapping_the_last_pieces_closes_the_order(screen: Screen) -> None:
    screen.ship()
    screen.finish_variant(L)
    assert post(screen, L, "", "5", ready="5").status_code == 303
    assert screen.status() is OrderStatus.DONE
    page = screen.page()
    assert has(page, "quality.scrap_note", count=5)
    assert has(page, "shipment.order_done_scrap")


def test_unknown_order_is_404(screen: Screen) -> None:
    response = screen.client.post("/ordres/999/pieces-abimees", content="", headers=FORM)
    assert response.status_code == 404


def test_damaged_pieces_are_counted_from_the_shipments_list(screen: Screen) -> None:
    page = screen.client.get("/envois").text
    url = f"/ordres/{screen.order_id}/pieces-abimees?liste=1"
    assert f'action="{url}"' in page and has(page, "shipment.send", quantity=12)
    variant = page.split('name="variant_id" value="')[1].split('"')[0]
    body = f"variant_id={variant}&ready=12&rework=9&scrap=9"
    refused = screen.client.post(url, content=body, headers=FORM)
    assert refused.status_code == 422 and has(refused.text, "quality.error.too_many")
    assert 'class="defects" open' in refused.text and 'value="9"' in refused.text
    noted = screen.client.post(url, content=body.replace("=9", "=1"), headers=FORM)
    assert noted.headers["location"] == f"/envois?abimees={screen.order_id}"
    page = screen.client.get(noted.headers["location"]).text
    assert has(page, "shipment.send", quantity=10) and "1 à retoucher, 1 à jeter" in page


def test_damaged_pieces_noted_from_the_order_page_are_confirmed(screen: Screen) -> None:
    noted = post(screen, M, "2", "1")
    page = screen.client.get(noted.headers["location"]).text
    assert "2 à retoucher, 1 à jeter." in page.split("<h2", 1)[0]
