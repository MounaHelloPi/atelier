"""Quantité coupée par le chat (tâche 3.6, ADR 0025) : mêmes contrôles et même enregistrement que
l'écran de la coupe."""

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.cutting import record_cut
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Article, Card, CardKind, CardStatus, ChatCard, ChatCardStatus
from atelier.orders import create_order, launch_order
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner
from tests.test_chat import T0, Script, _seed, act, count, db, say, send, use


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script) -> Iterator[TestClient]:
    shop = FakeShop({"H-S": "active", "H-M": "active"})
    app = create_app(
        database_url=database_url(),
        shop=shop,
        clock=lambda: T0 + timedelta(hours=2),
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _seed(s)
        hoodie = s.get(Article, 1)
        order = create_order(s, shop, hoodie, {"H-S": 25, "H-M": 10}, date(2027, 1, 20), actor="o")
        launch_order(s, order, actor="owner")
        s.flush()
        cuts = s.query(Card).filter_by(kind=CardKind.CUTTING).order_by(Card.id).all()
        cuts[0].status = CardStatus.DONE  # coupe de H-S finie ; celle de H-M pas encore
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def propose(client: TestClient, script: Script, **payload: Any) -> None:
    body = {"card_id": 1, "cut_quantity": 24, "batch_sizes": None} | payload
    script.next = [use("propose_cut", body), say("Vérifiez la carte.")]
    send(client, "La coupe des H-S est finie : 24 pièces")


def tool_result(script: Script) -> dict[str, Any]:
    return script.last.messages.calls[1]["messages"][-1]["content"][0]  # type: ignore[no-any-return]


def batches(client: TestClient) -> list[int]:
    with db(client) as s:
        rows = s.query(Card).filter_by(kind=CardKind.BATCH).order_by(Card.batch_number).all()
        return [c.quantity for c in rows]


def test_cuts_are_listed_for_the_agent(client: TestClient, script: Script) -> None:
    script.next = [use("list_cuts"), say("Une coupe attend sa quantité.")]
    send(client, "Quelles coupes sont finies ?")
    content = tool_result(script)["content"]
    assert '"card_id": 1' in content and '"sku": "H-S"' in content and '"ordered": 25' in content
    assert '"finished": true' in content and '"finished": false' in content


def test_nothing_is_cut_before_confirmation(client: TestClient, script: Script) -> None:
    propose(client, script)
    assert batches(client) == []
    page = client.get("/assistant").text
    assert escape(translate("fr", "chat.card.cut", order=1, sku="H-S")) in page
    assert escape(translate("fr", "chat.card.cut_quantity", quantity=24, ordered=25)) in page
    assert escape(translate("fr", "chat.card.cut_batches", sizes="10, 10, 4")) in page


def test_confirmation_creates_the_batches(client: TestClient, script: Script) -> None:
    propose(client, script, batch_sizes=[12, 12])
    act(client, "/chat/cartes/1/confirmer")
    act(client, "/chat/cartes/1/confirmer")
    assert batches(client) == [12, 12]  # une opération, deux lots ; double clic sans effet
    with db(client) as s:
        assert s.get(Card, 1).cut_quantity == 24
    assert 'href="/ordres/1/coupe"' in client.get("/assistant").text


@pytest.mark.parametrize(
    ("payload", "key"),
    [
        ({"card_id": 2}, "cut.error.not_finished"),
        ({"card_id": 99}, "chat.card.error.cut"),
        ({"batch_sizes": [10, 10]}, "cut.error.batch_sizes"),
        ({"cut_quantity": 0}, "chat.card.error.input"),
    ],
)
def test_wrong_cut_goes_back_to_the_agent(
    client: TestClient, script: Script, payload: dict[str, Any], key: str
) -> None:
    propose(client, script, **payload)
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key)
    assert count(client, ChatCard) == 0
    assert batches(client) == []  # la vérification n'a rien laissé


def test_cut_checked_again_when_confirmed(client: TestClient, script: Script) -> None:
    propose(client, script)
    with db(client) as s:  # saisie entre-temps à l'écran de la coupe, puis un lot commencé
        record_cut(s, s.get(Card, 1), 20, default_batch_size=10, actor="owner")
        s.query(Card).filter_by(kind=CardKind.BATCH).first().status = CardStatus.IN_PROGRESS
        s.commit()
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        card = s.get(ChatCard, 1)
        assert card.status is ChatCardStatus.INVALID
        assert card.error["key"] == "cut.error.batches_started"
    assert batches(client) == [10, 10]
