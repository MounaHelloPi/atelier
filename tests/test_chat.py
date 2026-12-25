"""Chat de la propriétaire (tâche 3.4, ADR 0025) : conversation, outils, cartes, mode secours."""

import json
import re
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import anthropic
import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.chat.agent import CHAT_SYSTEM, CHAT_TOOLS
from atelier.chat.service import HISTORY, confirm_card, screen_of
from atelier.chat.tools import CardRefusedError
from atelier.db import create_all, make_engine, make_session_factory
from atelier.i18n import load_catalog, translate
from atelier.llm.anthropic import outage_cause
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    ChatAuthor,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    ChatMessage,
    Event,
    Operation,
    OrderStatus,
    ProductionOrder,
    PunchKind,
)
from atelier.orders import StepInput, create_order, save_tech_sheet
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from tests.database import database_url
from tests.fake_anthropic import FakeClient, Response, connection_error, tool_use
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
HTMX = {**FORM, "HX-Request": "true"}
T0 = datetime(2027, 1, 4, 8, 0)
ORDER = {
    "article_id": 1,
    "lines": [{"sku": "H-S", "quantity": 20}],
    "due_date": "2027-01-20",
    "urgent": False,
}


def say(text: str) -> Response:
    return Response(content=[{"type": "text", "text": text}], stop_reason="end_turn")


def use(name: str, payload: dict[str, Any] | None = None) -> Response:
    return Response(content=[tool_use(name, payload)])


class Script:
    """Réponses du prochain message ; garde les clients pour lire ce qui a été envoyé."""

    def __init__(self) -> None:
        self.next: list[Response | Exception] = []
        self.clients: list[FakeClient] = []
        self.no_key = False

    def __call__(self) -> FakeClient:
        if self.no_key:
            raise RuntimeError("no Anthropic credentials configured")
        client = FakeClient(*self.next)
        self.clients.append(client)
        return client

    @property
    def last(self) -> FakeClient:
        return self.clients[-1]


def _seed(s: Any) -> None:
    asm = Operation(code="ASM", name="Assemblage")
    article = Article(name="Hoodie")
    s.add_all([asm, article, Article(name="Robe Amel")])
    s.flush()
    step = StepInput(operation_id=asm.id, estimated_seconds_per_piece=60)
    save_tech_sheet(s, article, instructions="Voir avec Amel", steps=[step], actor="owner")
    create_worker(s, "A1", "Amel", actor="owner")
    punch(s, "A1", PunchKind.ARRIVAL, at=T0)


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop({"H-S": "active", "H-M": "active"})


@pytest.fixture
def client(script: Script, shop: FakeShop) -> Iterator[TestClient]:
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
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def db(client: TestClient) -> Any:
    return client.app_state.session_factory()  # type: ignore[attr-defined]


def send(client: TestClient, text: str, screen: str = "/", headers: dict[str, str] = FORM) -> Any:
    return client.post(
        "/chat", content=urlencode({"text": text, "screen": screen}), headers=headers
    )


def act(client: TestClient, url: str, screen: str = "/", headers: dict[str, str] = FORM) -> Any:
    return client.post(url, content=urlencode({"screen": screen}), headers=headers)


def propose_order(client: TestClient, script: Script, **changes: Any) -> None:
    script.next = [use("propose_order", {**ORDER, **changes}), say("Vérifiez la carte.")]
    assert send(client, "20 hoodies S pour le 20 janvier").status_code == 303


def count(client: TestClient, model: type[Any]) -> int:
    with db(client) as s:
        return int(s.query(model).count())


# Une seule conversation, sur tous les écrans de la propriétaire ------------------------------
def test_conversation_and_pending_card_follow_every_screen(
    client: TestClient, script: Script
) -> None:
    propose_order(client, script)
    for path in (
        "/assistant",
        "/ordres",
        "/plan",
        "/machines",
        "/ouvrieres",
        "/articles",
    ):
        page = client.get(path).text
        assert "20 hoodies S pour le 20 janvier" in page, path
        assert "Vérifiez la carte." in page, path
        assert 'action="/chat/cartes/1/confirmer"' in page, path


@pytest.mark.parametrize("path", ["/pointage", "/grand-ecran"])
def test_no_chat_on_kiosk_screens(client: TestClient, script: Script, path: str) -> None:
    script.next = [say("Bonjour")]
    send(client, "Phrase à ne pas montrer")
    page = client.get(path).text
    assert 'id="chat"' not in page and "/chat" not in page and "ne pas montrer" not in page


def test_message_typed_on_home_survives_the_automatic_refresh(client: TestClient) -> None:
    """Le bloc rafraîchi toutes les 30 s ne contient pas la saisie : le texte en cours reste."""
    page = client.get("/").text
    start = page.index('id="today"')
    end = page.index("<!-- /today -->")
    assert not start < page.index('name="text"') < end


def test_open_screen_is_known_by_the_agent(client: TestClient, script: Script) -> None:
    script.next = [say("D'accord")]
    assert send(client, "Lance cet ordre", "/ordres/7").headers["location"] == "/ordres/7#chat"
    content = script.last.messages.calls[0]["messages"][-1]["content"]
    assert "ordre n° 7" in content and "2027-01-04" in content
    assert script.last.messages.calls[0]["output_config"] == {"effort": "medium"}


def test_instructions_say_the_owner_chooses_when_a_cut_exceeds_the_order() -> None:
    assert "toutes partent" not in CHAT_SYSTEM
    assert "commande seule" in CHAT_SYSTEM


def test_screen_never_redirects_elsewhere() -> None:
    for path in ("https://example.invalid/", "//example.invalid", "/pointage", "", "/ordres/x"):
        assert screen_of(path) in {"/", "/ordres"}
    assert screen_of("/ordres/3/lancer") == "/ordres/3"
    assert screen_of("/ordres/3/coupe") == "/ordres/3/coupe"
    assert screen_of("/ouvrieres/4/pointages") == "/ouvrieres"


def test_history_is_sent_bounded_and_starts_with_the_owner(
    client: TestClient, script: Script
) -> None:
    for i in range(HISTORY):
        script.next = [say(f"réponse {i}")]
        send(client, f"question {i}")
    messages = script.last.messages.calls[0]["messages"]
    assert len(messages) <= HISTORY and messages[0]["role"] == "user"
    text = script.last.messages.sent_text()
    assert f"réponse {HISTORY - 2}" in text and "question 0" not in text


def test_tools_and_instructions_are_cached_and_identical_every_turn(
    client: TestClient, script: Script
) -> None:
    """Cache de prompt : outils et consigne renvoyés à l'identique, repère sur la consigne, repère
    automatique pour la conversation. L'heure et l'écran restent dans le dernier message."""
    script.next = [use("list_orders"), say("Rien en cours.")]
    send(client, "Où en est-on ?")
    script.next = [say("D'accord")]
    send(client, "Merci", "/ordres/7")
    calls = [c for fake in script.clients for c in fake.messages.calls]
    assert len(calls) == 3
    for call in calls:
        assert call["system"] == calls[0]["system"] and call["tools"] == CHAT_TOOLS
        assert call["system"][-1]["cache_control"] == {"type": "ephemeral"}
        assert call["cache_control"] == {"type": "ephemeral"}
    assert "2027" not in calls[0]["system"][0]["text"]
    # Dans la boucle d'outils, l'appel suivant reprend tout le précédent : il se lit en cache.
    assert calls[1]["messages"][: len(calls[0]["messages"])] == calls[0]["messages"]


# Suivi ------------------------------
def test_follow_up_reads_first_names_not_codes(client: TestClient, script: Script) -> None:
    with db(client) as s:
        shop = FakeShop({"H-S": "active"})
        create_order(s, shop, s.get(Article, 1), {"H-S": 20}, date(2027, 1, 10), actor="owner")
        s.commit()
    names = ["list_articles", "list_orders", "list_workers", "list_cards", "get_plan"]
    reads = Response(content=[tool_use(n) for n in names])
    script.next = [reads, say("Un ordre est en brouillon.")]
    send(client, "Où en est-on ?")
    results = script.last.messages.calls[1]["messages"][-1]["content"]
    assert len(results) == 5 and not any(r.get("is_error") for r in results)
    sent = script.last.messages.sent_text()
    assert '\\"name\\": \\"Amel\\"' in sent and "Robe Amel" in sent and "H-S" in sent
    assert "A1" not in sent  # le code ne sert qu'à pointer (ADR 0062)


def test_no_tool_writes_or_touches_hours() -> None:
    names = {t["name"] for t in CHAT_TOOLS}
    assert names == {
        "list_articles",
        "list_machines",
        "list_operations",
        "list_orders",
        "list_workers",
        "list_cards",
        "get_plan",
        "propose_order",
        "propose_launch",
        "propose_changes",
        "find_skus",
        "propose_waiting_plan",
        "propose_skills",
        "propose_operation",
        "propose_article",
        "propose_sheet",
        "propose_cut",
        "propose_shipment",
        "list_cuts",
        "request_plan",
        "refuse_plan",
    }


def test_unknown_tool_is_an_error_not_a_crash(client: TestClient, script: Script) -> None:
    script.next = [use("delete_order", {"order_id": 1}), say("Impossible.")]
    send(client, "Supprime tout")
    assert script.last.messages.calls[1]["messages"][-1]["content"][0]["is_error"]


# Prénoms ------------------------------
@pytest.mark.parametrize("headers", [FORM, HTMX])
def test_first_name_is_sent_as_written(
    client: TestClient, script: Script, headers: dict[str, str]
) -> None:
    script.next = [say("C'est noté.")]
    assert send(client, "améL est absente", "/plan", headers).status_code in {200, 303}
    assert "améL est absente" in script.last.messages.sent_text()
    script.next = [say("Oui")]
    send(client, "Et les ordres ?")
    assert "améL est absente" in script.last.messages.sent_text()  # l'historique aussi


def test_empty_and_too_long_messages_are_refused(client: TestClient, script: Script) -> None:
    assert send(client, "   ").status_code == 422
    assert send(client, "a" * 2001).status_code == 422
    assert script.clients == []


# Cartes de confirmation ------------------------------
def test_nothing_is_saved_before_confirmation(client: TestClient, script: Script) -> None:
    propose_order(client, script)
    assert count(client, ProductionOrder) == 0
    page = client.get("/assistant").text
    assert "H-S" in page and "20/01/2027" in page and "Hoodie" in page
    assert act(client, "/chat/cartes/1/confirmer").status_code == 303
    with db(client) as s:
        order = s.query(ProductionOrder).one()
        assert order.status is OrderStatus.DRAFT and order.due_date == date(2027, 1, 20)
        assert [(line.variant.sku, line.quantity) for line in order.lines] == [("H-S", 20)]
        assert s.get(ChatCard, 1).status is ChatCardStatus.CONFIRMED
    assert 'href="/ordres/1"' in client.get("/plan").text


def test_confirming_twice_creates_one_order(client: TestClient, script: Script) -> None:
    propose_order(client, script)
    for _ in range(2):
        assert act(client, "/chat/cartes/1/confirmer").status_code == 303
    assert count(client, ProductionOrder) == 1


def test_simultaneous_confirmations_create_one_order(tmp_path: Any) -> None:
    """Deux clics lus avant toute écriture : le second est annulé en entier."""
    engine = make_engine(database_url(tmp_path / "chat.db"))
    create_all(engine)
    factory = make_session_factory(engine)
    shop = FakeShop({"H-S": "active"})
    with factory() as s:
        _seed(s)
        message = ChatMessage(at=T0, author="agent", text="Carte")
        s.add(message)
        s.flush()
        s.add(ChatCard(message_id=message.id, kind="order", payload=ORDER))
        s.commit()
    with factory() as a, factory() as b:
        first, second = a.get(ChatCard, 1), b.get(ChatCard, 1)
        assert first.status is second.status is ChatCardStatus.PENDING
        a.rollback()
        b.rollback()
        assert confirm_card(a, shop, first, at=T0, min_batches=5, actor="owner")
        a.commit()
        # `second` garde en mémoire l'ancien état : c'est la base qui tranche.
        second.__dict__["status"] = ChatCardStatus.PENDING
        assert not confirm_card(b, shop, second, at=T0, min_batches=5, actor="owner")
        b.rollback()
    with factory() as s:
        assert s.query(ProductionOrder).count() == 1
    engine.dispose()


def test_card_is_checked_again_when_confirmed(
    client: TestClient, script: Script, shop: FakeShop
) -> None:
    propose_order(client, script)
    with db(client) as s:  # entre-temps, la référence est prise par un autre article
        create_order(s, shop, s.get(Article, 2), {"H-S": 5}, date(2027, 1, 10), actor="owner")
        s.commit()
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, ProductionOrder) == 1
    page = client.get("/assistant").text
    assert str(escape(translate("fr", "form.error.sku_article"))) in page
    assert "/chat/cartes/1/confirmer" not in page


def test_shop_down_keeps_the_card(client: TestClient, script: Script, shop: FakeShop) -> None:
    propose_order(client, script)
    shop.throttle(count=1, retry_after=None)
    response = act(client, "/chat/cartes/1/confirmer", headers=HTMX)
    assert str(escape(translate("fr", "form.error.shop_unavailable"))) in response.text
    assert count(client, ProductionOrder) == 0
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, ProductionOrder) == 1


def test_refused_card_is_never_saved(client: TestClient, script: Script) -> None:
    propose_order(client, script)
    act(client, "/chat/cartes/1/refuser")
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, ProductionOrder) == 0
    script.next = [say("Compris")]
    send(client, "Laisse tomber")
    assert "refusé" in script.last.messages.sent_text()


def test_new_card_replaces_the_waiting_one(client: TestClient, script: Script) -> None:
    propose_order(client, script)
    propose_order(client, script, lines=[{"sku": "H-S", "quantity": 30}])
    with db(client) as s:
        states = [c.status for c in s.query(ChatCard).order_by(ChatCard.id)]
    assert states == [ChatCardStatus.REPLACED, ChatCardStatus.PENDING]
    act(client, "/chat/cartes/1/confirmer")
    assert count(client, ProductionOrder) == 0


def test_one_card_per_answer(client: TestClient, script: Script) -> None:
    both = Response(
        content=[
            tool_use("propose_order", ORDER, "a"),
            tool_use("propose_order", {**ORDER, "lines": [{"sku": "H-M", "quantity": 1}]}, "b"),
        ]
    )
    script.next = [both, say("Une carte à la fois.")]
    send(client, "Deux ordres")
    results = script.last.messages.calls[1]["messages"][-1]["content"]
    assert [bool(r.get("is_error")) for r in results] == [False, True]
    assert count(client, ChatCard) == 1


@pytest.mark.parametrize(
    ("changes", "key"),
    [
        ({"article_id": 99}, "form.error.article"),
        ({"due_date": "2027-01-03"}, "chat.card.error.past_due"),
        ({"lines": [{"sku": "X", "quantity": 1}]}, "form.error.unknown_sku"),
        ({"lines": [{"sku": "H-S", "quantity": 1}] * 2}, "form.error.sku_line"),
        ({"lines": [{"sku": "H-S", "quantity": 0}]}, "chat.card.error.input"),
        ({"lines": []}, "chat.card.error.input"),
        ({"due_date": "bientôt"}, "chat.card.error.input"),
    ],
)
def test_wrong_proposal_goes_back_to_the_agent(
    client: TestClient, script: Script, changes: dict[str, Any], key: str
) -> None:
    script.next = [use("propose_order", {**ORDER, **changes}), say("Il manque une information.")]
    send(client, "Un ordre")
    (result,) = script.last.messages.calls[1]["messages"][-1]["content"]
    params = {"skus": "X"} if key == "form.error.unknown_sku" else {}
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    assert count(client, ChatCard) == 0


def test_launch_from_the_chat(client: TestClient, script: Script) -> None:
    propose_order(client, script)
    act(client, "/chat/cartes/1/confirmer")
    script.next = [use("propose_launch", {"order_id": 1}), say("Confirmez le lancement.")]
    send(client, "Lance-le", "/ordres/1")
    assert "ordre n° 1" in script.last.messages.sent_text()
    with db(client) as s:
        assert s.get(ProductionOrder, 1).status is OrderStatus.DRAFT
    response = act(client, "/chat/cartes/2/confirmer", "/ordres/1", HTMX)
    assert response.headers["HX-Refresh"] == "true"  # la page montre l'ordre lancé
    act(client, "/chat/cartes/2/confirmer", "/ordres/1")
    with db(client) as s:
        assert s.get(ProductionOrder, 1).status is OrderStatus.LAUNCHED
        assert s.query(Card).count() == 1


def test_order_without_sheet_cannot_be_launched(client: TestClient, script: Script) -> None:
    with db(client) as s:
        shop = FakeShop({"H-M": "active"})
        create_order(s, shop, s.get(Article, 2), {"H-M": 5}, date(2027, 1, 10), actor="owner")
        s.commit()
    script.next = [use("propose_launch", {"order_id": 1}), say("La fiche manque.")]
    send(client, "Lance l'ordre 1")
    assert count(client, ChatCard) == 0


def test_unknown_card_is_404(client: TestClient) -> None:
    assert act(client, "/chat/cartes/9/confirmer").status_code == 404
    assert act(client, "/chat/cartes/9/refuser").status_code == 404


def test_confirming_elsewhere_keeps_the_open_form(client: TestClient, script: Script) -> None:
    """Une fiche à moitié saisie ne doit pas être rechargée."""
    propose_order(client, script)
    response = act(client, "/chat/cartes/1/confirmer", "/articles/1/fiche", HTMX)
    assert "HX-Refresh" not in response.headers and 'id="chat"' in response.text


# Mode secours ------------------------------
def _status(status: int, kind: str, message: str = "x") -> anthropic.APIStatusError:
    request = httpx.Request("POST", "https://example.invalid")
    body = {"type": "error", "error": {"type": kind, "message": message}}
    response = httpx.Response(status, request=request, json=body)
    cls = {
        401: anthropic.AuthenticationError,
        402: anthropic.PaymentRequiredError,
        403: anthropic.PermissionDeniedError,
        429: anthropic.RateLimitError,
        500: anthropic.InternalServerError,
        529: anthropic.OverloadedError,
    }.get(status, anthropic.BadRequestError)
    return cls("x", response=response, body=body)


CAUSES: list[tuple[Callable[[], Exception], str]] = [
    (connection_error, "offline"),
    (lambda: TypeError("no auth"), "no_key"),
    (lambda: _status(401, "authentication_error"), "key_refused"),
    (lambda: _status(403, "permission_error"), "key_refused"),
    (lambda: _status(402, "billing_error"), "no_credit"),
    (lambda: _status(429, "rate_limit_error"), "busy"),
    (lambda: _status(500, "api_error"), "busy"),
    (lambda: _status(529, "overloaded_error"), "busy"),
    (lambda: _status(400, "invalid_request_error"), "other"),
    # Crédit épuisé : l'API répond 400, pas 402 (vu le 13 décembre 2026).
    (
        lambda: _status(
            400,
            "invalid_request_error",
            "Your credit balance is too low to access the Anthropic API. Please go to Plans "
            "& Billing to upgrade or purchase credits.",
        ),
        "no_credit",
    ),
]


@pytest.mark.parametrize(("make", "cause"), CAUSES)
def test_each_outage_shows_its_cause_and_the_forms(
    client: TestClient, script: Script, make: Callable[[], Exception], cause: str
) -> None:
    assert outage_cause(make()) == cause
    assert '<details class="fallback" open' not in client.get("/ordres").text
    script.next = [make()]
    send(client, "Un message à garder")
    page = client.get("/ordres").text
    assert str(escape(translate("fr", f"chat.outage.{cause}"))) in page
    assert "Un message à garder" in page
    assert '<details class="fallback" open' in page and 'action="/ordres"' in page
    assert 'action="/chat/reessayer"' in page


def test_missing_key_is_an_outage(client: TestClient, script: Script) -> None:
    script.no_key = True
    send(client, "Bonjour")
    assert str(escape(translate("fr", "chat.outage.no_key"))) in client.get("/assistant").text


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_unfinished_answer_is_an_outage_too(client: TestClient, script: Script, stop: str) -> None:
    script.next = [Response(content=[], stop_reason=stop)]
    send(client, "Bonjour")
    cause = "refusal" if stop == "refusal" else "incomplete"
    assert str(escape(translate("fr", f"chat.outage.{cause}"))) in client.get("/assistant").text


def test_endless_tool_use_stops(client: TestClient, script: Script) -> None:
    script.next = [use("list_orders")] * 20
    send(client, "Bonjour")
    assert str(escape(translate("fr", "chat.outage.incomplete"))) in client.get("/assistant").text


def test_retry_brings_the_chat_back(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    send(client, "Où en est-on ?")
    script.next = [say("Tout avance.")]
    assert act(client, "/chat/reessayer", "/plan").headers["location"] == "/plan#chat"
    assert "Où en est-on ?" in script.last.messages.sent_text()
    page = client.get("/ordres").text
    assert "Tout avance." in page and "/chat/reessayer" not in page
    assert '<details class="fallback" open' not in page
    with db(client) as s:
        assert s.query(ChatMessage).count() == 2
    act(client, "/chat/reessayer")  # rien à réessayer : aucun appel facturé
    assert len(script.clients) == 2


def test_late_answer_does_not_hide_the_outage_of_the_next_message(client: TestClient) -> None:
    with db(client) as s:
        first = ChatMessage(at=T0, author=ChatAuthor.OWNER, text="Un")
        s.add(first)
        s.flush()
        s.add(ChatMessage(at=T0, author=ChatAuthor.OWNER, text="Deux", outage="offline"))
        s.flush()
        s.add(ChatMessage(at=T0, author=ChatAuthor.AGENT, text="À un", reply_to_id=first.id))
        s.commit()
    assert "/chat/reessayer" in client.get("/assistant").text


def test_card_prepared_before_an_outage_is_dropped(client: TestClient, script: Script) -> None:
    script.next = [use("propose_order", ORDER), connection_error()]
    send(client, "Un ordre")
    assert count(client, ChatCard) == 0


def test_forms_still_work_during_an_outage(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    send(client, "Bonjour")
    body = "article_id=1&due_date=2027-01-20&sku=H-S&quantity=20"
    assert client.post("/ordres", content=body, headers=FORM).status_code == 303
    assert client.post("/ordres/1/lancer").status_code == 303


# Trace et affichage ------------------------------
def test_conversation_is_traced(client: TestClient, script: Script) -> None:
    propose_order(client, script)
    act(client, "/chat/cartes/1/confirmer")
    with db(client) as s:
        kinds = [e.kind for e in s.query(Event).filter(Event.entity.in_(["chat", "chat_card"]))]
        turn = s.query(Event).filter_by(kind="chat.turn").one().payload
    assert kinds == ["chat.message", "chat.turn", "chat.card_proposed", "chat.card_confirmed"]
    assert turn["input_tokens"] == 200 and turn["error"] is None
    assert turn["cache_read_tokens"] == 0 and turn["cache_write_tokens"] == 0
    assert turn["answer"] == "Vérifiez la carte."
    assert turn["card"] == {"kind": "order", "payload": ORDER}
    assert any(b.get("type") == "tool_use" for b in turn["transcript"][1]["content"])


def test_outage_is_traced(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    send(client, "Bonjour")
    with db(client) as s:
        assert s.query(Event).filter_by(kind="chat.turn").one().payload["error"] == "offline"


def test_answer_is_escaped(client: TestClient, script: Script) -> None:
    script.next = [say("<script>alert(1)</script>")]
    send(client, "<b>gras</b>")
    page = client.get("/assistant").text
    assert "<script>alert(1)" not in page and "<b>gras</b>" not in page


def test_htmx_gets_only_the_chat(client: TestClient, script: Script) -> None:
    script.next = [say("Bonjour")]
    response = send(client, "Salut", "/plan", HTMX)
    assert response.status_code == 200
    assert "<html" not in response.text and 'id="chat"' in response.text
    assert 'name="screen" value="/plan"' in response.text


def test_refused_proposal_error_carries_its_key() -> None:
    error = CardRefusedError("form.error.article")
    assert (error.key, error.params, error.transient) == ("form.error.article", {}, False)


def test_every_state_has_its_text() -> None:
    keys = [f"chat.card.status.{s.value}" for s in ChatCardStatus if s.value != "pending"]
    keys += [f"chat.card.{k.value}" for k in ChatCardKind]
    keys += [f"chat.card.confirm.{k.value}" for k in ChatCardKind]
    keys += [f"chat.from.{a.value}" for a in ChatAuthor]
    for key in keys:
        assert load_catalog("fr")[key]


def test_screens_named_as_in_the_menu() -> None:
    """L'agent désigne les écrans par leur nom affiché : titre du plan, entrées du menu."""
    from pathlib import Path

    from atelier.chat.agent import CHAT_SYSTEM
    from atelier.chat.service import _describe_screen

    root = Path(__file__).resolve().parent.parent
    menu = (root / "src" / "atelier" / "templates" / "_nav.html").read_text(encoding="utf-8")
    assert translate("fr", "plan.title") == translate("fr", "nav.day_plan")
    assert translate("fr", "nav.day_plan") in CHAT_SYSTEM
    for key in ("nav.sheets", "nav.shipments", "nav.workers", "nav.machines", "nav.operations"):
        assert f'"{key}"' in menu
        assert translate("fr", key) in CHAT_SYSTEM
    assert translate("fr", "todo.title") in CHAT_SYSTEM
    for gone in ("Articles et fiches techniques", "Soucis", "Ordres", "imprévus"):
        assert gone not in CHAT_SYSTEM, gone
    entries = re.findall(r'\("(/[a-z-]+)", "([a-z_.]+)"', menu)
    owner = {path for path, _ in entries} - {"/", "/assistant", "/grand-ecran", "/pointage"}
    assert {"/machines", "/planifier"} <= owner
    for path in owner | {"/parametres"}:  # aucun écran du menu n'est pris pour l'accueil
        assert _describe_screen(screen_of(path), "fr") != "accueil", path
    assert _describe_screen("/machines", "fr") == translate("fr", "nav.machines")
    assert _describe_screen("/planifier", "fr") == translate("fr", "nav.plan_work")


def test_strict_schemas_stay_simple_enough_for_the_api() -> None:
    """L'API refuse une demande dont les schémas stricts sont trop complexes à compiler :
    20 outils stricts et 16 champs à plusieurs types au plus, et aucun `anyOf` ici."""

    def unions(node: Any) -> int:
        if isinstance(node, dict):
            return isinstance(node.get("type"), list) + sum(map(unions, node.values()))
        return sum(map(unions, node)) if isinstance(node, list) else 0

    strict = [t["input_schema"] for t in CHAT_TOOLS if t.get("strict")]
    assert 0 < len(strict) <= 20
    assert sum(map(unions, strict)) <= 16
    assert "anyOf" not in json.dumps(strict)
