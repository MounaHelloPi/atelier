"""Écran de l'ordre (tâche 1.8) : pièces prêtes, envoi validé par la propriétaire, rejeu."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import OrderStatus, ProductionOrder, Punch, Shipment, ShipmentStatus
from atelier.shop import FakeShop
from atelier.variants import variant_name
from tests.database import database_url
from tests.owner import login_owner
from tests.test_delivery import L, M, Workshop

FORM = {"content-type": "application/x-www-form-urlencoded"}

M_NAME = variant_name(M, "fr")


class Screen:
    def __init__(self) -> None:
        self.shop = FakeShop({M: "active", L: "archived"})
        self.app = create_app(database_url=database_url(), shop=self.shop)
        create_all(self.app.state.engine)
        with self.app.state.session_factory() as s:
            ws = Workshop(s, shop=self.shop)
            ws.finish_variant(M)
            s.commit()
            self.order_id = ws.order.id
        self.client = login_owner(TestClient(self.app, follow_redirects=False))

    def finish_variant(self, sku: str) -> None:
        with self.app.state.session_factory() as s:
            ws = Workshop.__new__(Workshop)
            ws.s, ws.shop = s, self.shop
            ws.order = s.get(ProductionOrder, self.order_id)
            ws.at = s.query(func.max(Punch.at)).scalar()
            ws.finish_variant(sku)
            s.commit()

    def page(self) -> str:
        return self.client.get(f"/ordres/{self.order_id}").text

    def ship(self) -> object:
        return self.client.post(f"/ordres/{self.order_id}/envois", content="", headers=FORM)

    def shipments(self) -> list[tuple[ShipmentStatus, int]]:
        with self.app.state.session_factory() as s:
            return [(sh.status, sh.id) for sh in s.query(Shipment).order_by(Shipment.id)]

    def status(self) -> OrderStatus:
        with self.app.state.session_factory() as s:
            return s.get(ProductionOrder, self.order_id).status  # type: ignore[union-attr]


@pytest.fixture
def screen() -> Iterator[Screen]:
    sc = Screen()
    with sc.client:
        yield sc


def test_order_page_shows_ready_pieces_and_the_validate_button(screen: Screen) -> None:
    page = screen.page()
    assert escape(translate("fr", "shipment.ready_title")) in page
    assert M in page
    assert f'action="/ordres/{screen.order_id}/envois"' in page


def test_validated_shipment_goes_to_the_shop(screen: Screen) -> None:
    response = screen.ship()
    assert response.status_code == 303  # type: ignore[attr-defined]
    assert screen.shop.stock == {M: 12}
    assert [st for st, _ in screen.shipments()] == [ShipmentStatus.SENT]
    assert screen.status() is OrderStatus.PARTIALLY_DELIVERED  # L pas encore finie
    assert escape(translate("fr", "shipment.status.sent")) in screen.page()


def test_order_is_done_when_its_last_pieces_are_sent(screen: Screen) -> None:
    screen.ship()
    screen.finish_variant(L)
    screen.ship()
    assert screen.status() is OrderStatus.DONE
    assert screen.shop.stock == {M: 12, L: 5}
    page = screen.page()
    assert escape(translate("fr", "order_status.done")) in page
    assert f'action="/ordres/{screen.order_id}/envois"' not in page


def test_shop_down_keeps_the_shipment_pending_then_replay(screen: Screen) -> None:
    screen.shop.available = False
    refused = screen.ship()
    assert refused.status_code == 422  # type: ignore[attr-defined]
    assert escape(translate("fr", "shipment.error.unavailable")) in refused.text  # type: ignore[attr-defined]
    [(status, shipment_id)] = screen.shipments()
    assert status is ShipmentStatus.PENDING
    page = screen.page()
    assert f'action="/ordres/{screen.order_id}/envois/{shipment_id}/renvoyer"' in page
    assert f'action="/ordres/{screen.order_id}/envois"' not in page  # pas de nouvel envoi

    screen.shop.available = True
    replay = screen.client.post(
        f"/ordres/{screen.order_id}/envois/{shipment_id}/renvoyer", content="", headers=FORM
    )
    assert replay.status_code == 303
    again = screen.client.post(
        f"/ordres/{screen.order_id}/envois/{shipment_id}/renvoyer", content="", headers=FORM
    )
    assert again.status_code == 303
    assert screen.shop.stock == {M: 12}  # aucun doublon
    assert [st for st, _ in screen.shipments()] == [ShipmentStatus.SENT]


def test_rate_limited_shop_shows_the_delay(screen: Screen) -> None:
    screen.shop.throttle(count=1, retry_after=7)
    refused = screen.ship()
    assert refused.status_code == 422  # type: ignore[attr-defined]
    expected = translate("fr", "shipment.error.rate_limited", seconds=7)
    assert escape(expected) in refused.text  # type: ignore[attr-defined]


def test_nothing_ready_is_refused_with_a_message(screen: Screen) -> None:
    screen.ship()
    refused = screen.ship()
    assert refused.status_code == 422  # type: ignore[attr-defined]
    assert escape(translate("fr", "shipment.error.nothing_ready")) in refused.text  # type: ignore[attr-defined]


def test_replay_of_an_unknown_shipment_is_404(screen: Screen) -> None:
    response = screen.client.post(
        f"/ordres/{screen.order_id}/envois/999/renvoyer", content="", headers=FORM
    )
    assert response.status_code == 404


# Page Envois (tâche 4.7) ------------------------------------------------------------------
def _main(page: str) -> str:
    return page.split("<main", 1)[1].split("</main>", 1)[0]


def test_shipments_page_sends_and_comes_back(screen: Screen) -> None:
    url = f"/ordres/{screen.order_id}/envois?liste=1"
    page = _main(screen.client.get("/envois").text)
    assert M_NAME in page and f'action="{url}"' in page
    sent = screen.client.post(url, content="", headers=FORM)
    assert sent.status_code == 303 and sent.headers["location"] == "/envois?envoye=1"
    assert screen.shop.stock == {M: 12}
    page = _main(screen.client.get(sent.headers["location"]).text)
    assert "la boutique a reçu 12 pièces" in page
    assert "<form" not in page and M_NAME in page  # l'envoi reçu est listé


def test_shipments_page_keeps_a_failed_shipment_then_replays_it(screen: Screen) -> None:
    screen.shop.available = False
    refused = screen.client.post(
        f"/ordres/{screen.order_id}/envois?liste=1", content="", headers=FORM
    )
    assert refused.status_code == 422
    page = _main(refused.text)
    assert escape(translate("fr", "shipment.error.unavailable")) in page
    [(_, shipment_id)] = screen.shipments()
    waiting = _main(screen.client.get(f"/envois?envoye={shipment_id}").text)
    assert "la boutique a reçu" not in waiting  # rien n'est confirmé avant sa réponse
    replay = f"/ordres/{screen.order_id}/envois/{shipment_id}/renvoyer?liste=1"
    assert page.count("<form") == 1 and f'action="{replay}"' in page

    screen.shop.available = True
    for _ in range(2):  # double clic
        response = screen.client.post(replay, content="", headers=FORM)
        assert response.headers["location"] == f"/envois?envoye={shipment_id}"
    assert screen.shop.stock == {M: 12}


def test_shipments_page_refuses_when_nothing_is_ready(screen: Screen) -> None:
    screen.ship()
    refused = screen.client.post(
        f"/ordres/{screen.order_id}/envois?liste=1", content="", headers=FORM
    )
    assert refused.status_code == 422
    assert escape(translate("fr", "shipment.error.nothing_ready")) in _main(refused.text)


def test_menu_shows_the_waiting_shipments(screen: Screen) -> None:
    menu = screen.client.get("/").text.split("<nav", 1)[1].split("</nav>", 1)[0]
    entry = menu.split('href="/envois"', 1)[1].split("</a>", 1)[0]
    assert str(escape(translate("fr", "nav.to_ship", count=1))) in entry


@pytest.mark.parametrize("from_list", [True, False])
def test_the_owner_keeps_pieces_unknown_to_the_shop(from_list: bool) -> None:
    screen = Screen()
    screen.finish_variant(L)
    del screen.shop.skus[M]
    keep = str(escape(translate("fr", "shipment.keep_unknown", quantity=12)))
    page = screen.ship().text  # type: ignore[attr-defined]
    assert str(escape(translate("fr", "shipment.error.unknown_sku", skus=M))) in page
    listing = screen.client.get("/envois").text
    assert keep in page and keep in listing and "renvoyer" in listing
    ((_, shipment_id),) = screen.shipments()
    url = f"/ordres/{screen.order_id}/envois/{shipment_id}/garder"
    response = screen.client.post(url + ("?liste=1" if from_list else ""))
    expected = "/envois" if from_list else f"/ordres/{screen.order_id}"
    assert response.status_code == 303 and response.headers["location"] == expected
    assert screen.status() is OrderStatus.DONE and screen.shop.stock == {L: 5}
    page = screen.page()
    assert str(escape(translate("fr", "shipment.order_done_kept"))) in page
    kept = translate("fr", "shipment.kept_line", sku=M_NAME, quantity=12)
    assert str(escape(kept)) in page
    assert screen.client.post(f"/ordres/99/envois/{shipment_id}/garder").status_code == 404


# Confirmation sur la page de la commande (1er janvier 2027) ---------------------------------
def test_order_page_confirms_what_the_shop_received(screen: Screen) -> None:
    sent = screen.ship()
    url = f"/ordres/{screen.order_id}?envoye=1"
    assert sent.headers["location"] == url  # type: ignore[attr-defined]
    assert "la boutique a reçu 12 pièces" in _main(screen.client.get(url).text)
    assert "la boutique a reçu" not in _main(screen.page())


def test_order_page_confirms_nothing_before_the_shop_answers(screen: Screen) -> None:
    screen.shop.available = False
    refused = _main(screen.ship().text)  # type: ignore[attr-defined]
    assert str(escape(translate("fr", "shipment.pending_alert"))) not in refused  # un seul message
    [(_, shipment_id)] = screen.shipments()
    page = _main(screen.client.get(f"/ordres/{screen.order_id}?envoye={shipment_id}").text)
    assert "la boutique a reçu" not in page
    assert str(escape(translate("fr", "shipment.pending_alert"))) in page


def test_order_page_ignores_the_shipment_of_another_order(screen: Screen) -> None:
    screen.ship()
    with screen.app.state.session_factory() as s:
        first = s.get_one(ProductionOrder, screen.order_id)
        other = ProductionOrder(article=first.article, due_date=first.due_date)
        other.status = OrderStatus.LAUNCHED
        s.add(other)
        s.commit()
        other_id = other.id
    page = _main(screen.client.get(f"/ordres/{other_id}?envoye=1").text)
    assert "la boutique a reçu" not in page


def test_the_decision_opens_on_the_shipment(screen: Screen) -> None:
    assert f'href="/ordres/{screen.order_id}#envois"' in screen.client.get("/").text
    assert 'id="envois"' in screen.page()
