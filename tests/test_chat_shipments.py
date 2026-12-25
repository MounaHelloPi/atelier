"""Envoi en stock par le chat (tâche 3.6, ADR 0025) : même validation et même envoi que l'écran
de l'ordre ; rien ne part à la boutique avant la confirmation."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import ChatCard, ChatCardStatus, OrderStatus, ProductionOrder, Shipment
from atelier.shipments import validate_shipment
from atelier.shop import FakeShop
from atelier.variants import variant_name
from tests.database import database_url
from tests.owner import login_owner
from tests.test_chat import Script, act, count, db, say, send, use
from tests.test_delivery import L, M, Workshop

M_NAME = variant_name(M, "fr")


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop({M: "active", L: "archived"})


@pytest.fixture
def client(script: Script, shop: FakeShop) -> Iterator[TestClient]:
    app = create_app(
        database_url=database_url(), shop=shop, agent_client=script, replan_check_seconds=None
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        Workshop(s, shop=shop).finish_variant(M)  # ordre 1 : 12 M prêtes, L pas finie
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def propose(client: TestClient, script: Script, order_id: int = 1) -> None:
    script.next = [use("propose_shipment", {"order_id": order_id}), say("Vérifiez la carte.")]
    send(client, "Envoie les pièces prêtes en stock")


def tool_result(script: Script) -> dict[str, Any]:
    return script.last.messages.calls[1]["messages"][-1]["content"][0]  # type: ignore[no-any-return]


def test_nothing_leaves_before_confirmation(
    client: TestClient, script: Script, shop: FakeShop
) -> None:
    propose(client, script)
    assert shop.stock == {} and count(client, Shipment) == 0
    page = client.get("/assistant").text
    assert escape(translate("fr", "chat.card.shipment", order=1, article="Robe")) in page
    assert escape(translate("fr", "chat.card.line", sku=M_NAME, quantity=12)) in page
    assert escape(translate("fr", "chat.card.shipment_note")) in page


def test_confirmation_sends_to_the_shop_once(
    client: TestClient, script: Script, shop: FakeShop
) -> None:
    propose(client, script)
    act(client, "/chat/cartes/1/confirmer")
    act(client, "/chat/cartes/1/confirmer")
    assert shop.stock == {M: 12} and count(client, Shipment) == 1
    with db(client) as s:
        assert s.get(ProductionOrder, 1).status is OrderStatus.PARTIALLY_DELIVERED
        assert s.get(ChatCard, 1).status is ChatCardStatus.CONFIRMED
    assert 'href="/ordres/1"' in client.get("/assistant").text


def test_shop_down_keeps_the_shipment_waiting(
    client: TestClient, script: Script, shop: FakeShop
) -> None:
    propose(client, script)
    shop.available = False
    response = act(client, "/chat/cartes/1/confirmer")
    assert escape(translate("fr", "shipment.error.unavailable")) in response.text
    with db(client) as s:
        assert s.get(ChatCard, 1).status is ChatCardStatus.CONFIRMED  # l'envoi est enregistré
        assert s.query(Shipment).one().status.value == "pending"  # à renvoyer depuis l'ordre
    assert shop.stock == {}


@pytest.mark.parametrize(
    ("order_id", "key"), [(99, "chat.card.error.order"), (1, "shipment.error.pending")]
)
def test_wrong_shipment_goes_back_to_the_agent(
    client: TestClient, script: Script, order_id: int, key: str
) -> None:
    if key == "shipment.error.pending":
        with db(client) as s:  # envoi déjà validé, pas encore passé
            validate_shipment(s, s.get(ProductionOrder, 1), actor="owner")
            s.commit()
    propose(client, script, order_id)
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key)
    assert count(client, ChatCard) == 0


def test_shipment_checked_again_when_confirmed(
    client: TestClient, script: Script, shop: FakeShop
) -> None:
    propose(client, script)
    client.post("/ordres/1/envois", content="", headers={"content-type": "text/plain"})
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        card = s.get(ChatCard, 1)
        assert card.status is ChatCardStatus.INVALID
        assert card.error["key"] == "shipment.error.nothing_ready"
    assert shop.stock == {M: 12}
