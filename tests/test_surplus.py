"""Coupe plus grande que la commande (décision du 13 décembre 2026) : à l'envoi, la propriétaire
choisit d'envoyer la commande seule ou tout ; le surplus gardé reste à l'atelier et l'ordre se
termine quand même."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Event, KeptPiece, OrderStatus, ProductionOrder, Shipment
from atelier.shipments import (
    ShipmentChoice,
    ShipmentRefusedError,
    complete_order_if_all_sent,
    send_shipment,
    surplus,
    validate_shipment,
)
from atelier.shop import FakeShop
from atelier.variants import variant_name
from tests.database import database_url
from tests.owner import login_owner
from tests.test_chat import Script, act, count, db, say, send, use
from tests.test_delivery import L, M, Workshop

FORM = {"content-type": "application/x-www-form-urlencoded"}

M_NAME = variant_name(M, "fr")


@pytest.fixture
def ws(session: Session) -> Workshop:
    return Workshop(session, cuts={M: [10, 4]})  # 14 M coupées pour 12 commandées


def _surplus(ws: Workshop) -> dict[str, int]:
    by_id = {v: k for k, v in ws.variants.items()}
    return {by_id[v]: q for v, q in surplus(ws.s, ws.order).items()}


def _send(ws: Workshop, choice: ShipmentChoice | None = None) -> Shipment | None:
    shipment = validate_shipment(ws.s, ws.order, actor="owner", choice=choice)
    if shipment is not None:
        send_shipment(ws.s, ws.shop, shipment, actor="owner")
    return shipment


def test_surplus_is_what_goes_beyond_the_order(ws: Workshop) -> None:
    ws.finish_variant(M)
    assert ws.ready() == {M: 14}
    assert _surplus(ws) == {M: 2}


def test_no_surplus_when_the_cut_matches_the_order(session: Session) -> None:
    ws = Workshop(session)
    ws.finish_variant(M)
    assert _surplus(ws) == {}
    assert validate_shipment(ws.s, ws.order, actor="owner") is not None  # sans choix, comme avant


def test_the_owner_must_choose_when_there_is_a_surplus(ws: Workshop) -> None:
    ws.finish_variant(M)
    with pytest.raises(ShipmentRefusedError) as err:
        validate_shipment(ws.s, ws.order, actor="owner")
    assert err.value.key == "shipment.error.choose"


def test_sending_everything_ships_the_surplus_too(ws: Workshop) -> None:
    ws.finish_variant(M)
    _send(ws, ShipmentChoice.ALL)
    assert ws.shop.stock == {M: 14}
    assert ws.s.scalars(select(KeptPiece)).all() == []


def test_sending_the_order_only_keeps_the_surplus_at_the_workshop(ws: Workshop) -> None:
    ws.finish_variant(M)
    _send(ws, ShipmentChoice.ORDER)
    assert ws.shop.stock == {M: 12}
    kept = ws.s.scalars(select(KeptPiece)).one()
    assert (kept.variant_id, kept.quantity) == (ws.variants[M], 2)
    assert ws.ready() == {}  # le surplus gardé n'est plus proposé
    kinds = [e.kind for e in ws.s.scalars(select(Event).where(Event.entity == "order"))]
    assert "order.surplus_kept" in kinds


def test_the_order_ends_with_its_surplus_kept(ws: Workshop) -> None:
    ws.finish_variant(M)
    _send(ws, ShipmentChoice.ORDER)
    ws.finish_variant(L)
    _send(ws)  # L : pas de surplus, pas de choix
    assert complete_order_if_all_sent(ws.s, ws.order, actor="owner") is True
    assert ws.order.status is OrderStatus.DONE


def test_only_the_part_beyond_the_order_is_surplus_after_a_first_shipment(
    ws: Workshop,
) -> None:
    for card in ws.batches(M, "ASM"):
        ws.finish(card)
    ws.finish(ws.batches(M, "FIN")[0])  # lot de 10 : dans la commande
    assert _surplus(ws) == {}
    _send(ws)
    ws.finish(ws.batches(M, "FIN")[1])  # lot de 4 : 2 dans la commande, 2 en trop
    assert _surplus(ws) == {M: 2}
    _send(ws, ShipmentChoice.ORDER)
    assert ws.shop.stock == {M: 12}


def test_keeping_a_surplus_alone_sends_nothing_and_can_end_the_order(session: Session) -> None:
    ws = Workshop(session, cuts={M: [12, 3]})
    for card in ws.batches(M, "ASM"):
        ws.finish(card)
    ws.finish(ws.batches(M, "FIN")[0])
    _send(ws)
    ws.finish_variant(L)
    _send(ws)
    ws.finish(ws.batches(M, "FIN")[1])  # 3 pièces, toutes en trop
    assert _send(ws, ShipmentChoice.ORDER) is None
    assert ws.order.status is OrderStatus.DONE
    assert ws.shop.stock == {M: 12, L: 5}


# Écrans ----------------------------------------------------------------------------
@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script) -> Iterator[TestClient]:
    shop = FakeShop({M: "active", L: "archived"})
    app = create_app(
        database_url=database_url(), shop=shop, agent_client=script, replan_check_seconds=None
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        Workshop(s, shop=shop, cuts={M: [10, 4]}).finish_variant(M)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        c.shop = shop  # type: ignore[attr-defined]
        yield c


def _choices(page: str) -> None:
    assert escape(translate("fr", "shipment.surplus", sku=M_NAME, quantity=2)) in page
    assert escape(translate("fr", "shipment.validate_order", quantity=12)) in page
    assert escape(translate("fr", "shipment.validate_all", quantity=14)) in page


def test_order_screen_offers_both_choices(client: TestClient) -> None:
    page = client.get("/ordres/1").text
    _choices(page)
    assert escape(translate("fr", "shipment.send", quantity=14)) not in page


def test_order_screen_sends_the_order_only(client: TestClient) -> None:
    response = client.post("/ordres/1/envois", content="choix=commande", headers=FORM)
    assert response.status_code == 303
    assert client.shop.stock == {M: 12}  # type: ignore[attr-defined]
    page = client.get("/ordres/1").text
    assert escape(translate("fr", "shipment.kept_line", sku=M_NAME, quantity=2)) in page


def test_order_screen_without_a_choice_is_refused(client: TestClient) -> None:
    response = client.post("/ordres/1/envois")
    assert response.status_code == 422
    assert escape(translate("fr", "shipment.error.choose")) in response.text
    assert client.shop.stock == {}  # type: ignore[attr-defined]


def test_shipments_list_offers_both_choices(client: TestClient) -> None:
    _choices(client.get("/envois").text)
    response = client.post("/ordres/1/envois?liste=1", content="choix=tout", headers=FORM)
    assert response.headers["location"] == "/envois?envoye=1"
    assert client.shop.stock == {M: 14}  # type: ignore[attr-defined]


def test_chat_card_offers_both_choices(client: TestClient, script: Script) -> None:
    script.next = [use("propose_shipment", {"order_id": 1}), say("Vérifiez la carte.")]
    send(client, "Envoie les pièces prêtes en stock")
    _choices(client.get("/assistant").text)
    client.post("/chat/cartes/1/confirmer", content="screen=/&choix=commande", headers=FORM)
    assert client.shop.stock == {M: 12}  # type: ignore[attr-defined]
    assert count(client, KeptPiece) == 1
    with db(client) as s:
        assert s.get(ProductionOrder, 1).status is OrderStatus.PARTIALLY_DELIVERED


def test_chat_card_without_a_choice_stays_pending(client: TestClient, script: Script) -> None:
    script.next = [use("propose_shipment", {"order_id": 1}), say("Vérifiez la carte.")]
    send(client, "Envoie les pièces prêtes en stock")
    page = act(client, "/chat/cartes/1/confirmer").text
    assert escape(translate("fr", "shipment.error.choose")) in page
    assert client.shop.stock == {}  # type: ignore[attr-defined]
