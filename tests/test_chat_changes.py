"""Lot de changements (tâche 7.5, ADR 0039) : proposé, simulé, validé, périmé, annulé en bloc."""

import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.blockages import close_blockage, open_blockage, open_blockages
from atelier.config import STARTING_SKUS, WIDE_SKUS
from atelier.cutting import record_cut
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Base,
    BlockageCause,
    Card,
    CardStatus,
    ChatCard,
    ChatCardStatus,
    Event,
    Operation,
    OrderStatus,
    Plan,
    PlanStatus,
    ProductionOrder,
    Punch,
    PunchKind,
    Variant,
    Worker,
)
from atelier.names import worker_names
from atelier.orders import StepInput, create_article, create_order, launch_order, save_tech_sheet
from atelier.picks import chosen_lots, place, put_back
from atelier.planning.service import current_plan, replay_decision, set_skills
from atelier.punching import create_worker, current_card, is_available, punch
from atelier.shop import FakeShop
from atelier.starting_data import fill
from tests.database import database_url
from tests.owner import login_owner
from tests.test_chat import Script, act, count, db, say, send, use

T0 = datetime(2027, 1, 4, 8, 0)
DUE = "2027-01-15"
COLORS, SIZES = ("BLANC", "NOIR", "BLEU"), ("46", "48", "50", "52", "54")
WIDE = [f"PANT-LARGE-{c}-{s}" for c in COLORS for s in SIZES]


class Clock:
    now = T0 + timedelta(hours=2)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(dict.fromkeys([*WIDE, "VEST-MOL-NUIT-50"], "active"))


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script, shop: FakeShop, clock: Clock) -> Iterator[TestClient]:
    """Ordre 1 : une veste. C01 et C02 coupent et assemblent, C06 est la seule à broder et brode.
    Un plan est validé."""
    app = create_app(
        database_url=database_url(),
        shop=shop,
        clock=clock,
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _seed(s, shop)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        c.post("/plan/proposer")
        c.post("/plan/1/valider")
        yield c


def _seed(s: Session, shop: FakeShop) -> None:
    sewing = Operation(code="ASSEMB", name="Assemblage")
    embroidery = Operation(code="BRODE", name="Broderie")
    s.add_all([sewing, embroidery])
    s.flush()
    jacket = create_article(s, "Veste brodée", actor="test")
    wide = create_article(s, "Pantalon large", actor="test")
    s.add(Variant(article_id=wide.id, sku=WIDE[0]))
    for article, operations in ((jacket, (embroidery, sewing)), (wide, (sewing,))):
        steps = [StepInput(operation_id=o.id, estimated_seconds_per_piece=300) for o in operations]
        save_tech_sheet(s, article, instructions="", steps=steps, actor="test")
    skills = {"C01": sewing, "C02": sewing, "C06": embroidery}
    for code, operation in skills.items():
        worker = create_worker(s, code, f"Fictive{code}", actor="test")
        set_skills(s, worker, {operation.id}, can_cut=code != "C06", actor="test")
        punch(s, code, PunchKind.ARRIVAL, at=T0)
    order = create_order(s, shop, jacket, {"VEST-MOL-NUIT-50": 10}, date(2027, 1, 20), actor="test")
    launch_order(s, order, actor="test")
    cut = s.query(Card).one()
    punch(s, "C01", PunchKind.CARD_START, at=T0, card_id=cut.id)
    punch(s, "C01", PunchKind.CARD_END, at=T0 + timedelta(minutes=30), card_id=cut.id)
    record_cut(s, cut, 10, default_batch_size=10, actor="test")
    batch = s.query(Card).filter_by(operation_id=embroidery.id).one()
    punch(s, "C06", PunchKind.CARD_START, at=T0 + timedelta(hours=1), card_id=batch.id)


def leaves(code: str = "C06") -> dict[str, Any]:
    return {"type": "presence", "worker": f"Fictive{code}", "present": False}


def comes(code: str = "C06") -> dict[str, Any]:
    return {"type": "presence", "worker": f"Fictive{code}", "present": True}


def urgent(order_id: int = 1, value: bool = True) -> dict[str, Any]:
    return {"type": "urgency", "order_id": order_id, "urgent": value}


def wide_order(skus: list[str] = WIDE, quantity: int = 1) -> dict[str, Any]:
    return {
        "type": "order",
        "article_id": 2,
        "lines": [{"sku": sku, "quantity": quantity} for sku in skus],
        "due_date": DUE,
        "urgent": True,
    }


def stops(**target: Any) -> dict[str, Any]:
    return {"type": "blockage", "operation": None, "card_id": None, "cause": "machine", **target}


def propose(client: TestClient, script: Script, *changes: dict[str, Any]) -> dict[str, Any]:
    script.next = [use("propose_changes", {"changes": list(changes)}), say("Voici.")]
    send(client, "Voilà ce qui change", "/plan")
    (result,) = script.last.messages.calls[1]["messages"][-1]["content"]
    return dict(result)


def confirm(client: TestClient, card_id: int = 1) -> None:
    act(client, f"/chat/cartes/{card_id}/confirmer")


def undo(client: TestClient, card_id: int = 1):  # type: ignore[no-untyped-def]
    return act(client, f"/chat/cartes/{card_id}/annuler")


def html(key: str, **params: object) -> str:
    return str(escape(translate("fr", key, **params)))


def rows(client: TestClient) -> dict[str, int]:
    """Tout ce qui est en base, conversation et journal du chat mis à part."""
    with db(client) as s:
        return {
            t.name: s.query(t).count()
            for t in Base.metadata.sorted_tables
            if not t.name.startswith("chat_") and t.name != "event"
        }


def followed(client: TestClient) -> tuple[int, dict[int, str]]:
    with db(client) as s:
        plan = current_plan(s)
        assert plan is not None
        return plan.id, {a.card_id: a.worker.code for a in plan.assignments}


# L'exemple de la propriétaire ---------------------------------
def test_embroiderer_leaves_and_an_urgent_order_comes_in(
    client: TestClient, script: Script, clock: Clock
) -> None:
    """« La brodeuse est partie, reporte le lot de broderie. Une commande urgente de pantalons
    larges, blanc, noir et bleu, taille 46 à 54, après les lots en cours. »"""
    # 1. Il manque l'échéance et le sens de « 5 par couleur » : l'agent demande, rien n'est fait.
    before = rows(client)
    script.next = [say("Pour quand ? Et 5 pièces par couleur en tout, ou 5 par taille ?")]
    send(client, "C06 est partie, et une commande urgente de 5 pantalons larges par couleur")
    assert count(client, ChatCard) == 0

    # 2. Tout est dit : les références viennent du code, le lot est simulé, rien n'est écrit.
    script.next = [
        use("find_skus", {"article_id": 2, "colors": ["blanc", "Noir", "bleu"], "sizes": SIZES}),
        use("propose_changes", {"changes": [leaves(), wide_order()]}),
        say("Voici les changements et le nouveau plan."),
    ]
    send(client, "5 en tout par couleur, pour le 15 janvier", "/plan")
    calls = script.last.messages.calls
    found = json.loads(calls[1]["messages"][-1]["content"][0]["content"])
    assert found == {"skus": WIDE, "not_in_shop": []}
    told = json.loads(calls[2]["messages"][-1]["content"][0]["content"])
    assert translate("fr", "chat.changes.fact.absent", worker="FictiveC06") in told["compris"]
    assert any("15 références × 1 = 15 pièces" in fact for fact in told["compris"])
    assert any(effect.startswith("En pause") for effect in told["effets"])
    assert any(effect.startswith("Références ajoutées") for effect in told["effets"])
    assert rows(client) == before
    page = client.get("/plan").text
    assert html("chat.changes.effects") in page and html("chat.card.confirm.changes") in page

    # 3. Elle valide : tout est enregistré d'un coup, à l'heure de la validation.
    clock.now += timedelta(minutes=10)
    confirm(client)
    with db(client) as s:
        gone = s.query(Worker).filter_by(code="C06").one()
        assert not is_available(s, gone, clock.now)
        departure = s.query(Punch).filter_by(kind=PunchKind.DEPARTURE).one()
        assert departure.at == clock.now
        embroidery = s.get(Card, departure.card_id)
        assert embroidery is not None and embroidery.status is CardStatus.PAUSED
        order = s.get(ProductionOrder, 2)
        assert order is not None and order.urgent and order.status is OrderStatus.LAUNCHED
        assert s.query(Variant).filter_by(article_id=2).count() == 15
        plan = current_plan(s)
        assert plan is not None and plan.id != 1
        waiting = {u["card_id"] for u in plan.unassigned}
        assert departure.card_id in waiting  # la broderie attend, personne d'autre ne sait
        cuts = {c.id for c in s.query(Card).filter_by(order_id=2)}
        assert len(cuts) == 15
        assert cuts <= {a.card_id for a in plan.assignments}
        for event in s.query(Event).filter_by(kind="plan.decision"):
            assert replay_decision(s, event.id) == []

    # 4. Elle change d'avis : tout revient, le plan d'avant aussi.
    assert html("chat.changes.undo") in client.get("/plan").text
    undo(client)
    with db(client) as s:
        back = s.query(Worker).filter_by(code="C06").one()
        running = current_card(s, back)
        assert is_available(s, back, clock.now) and running is not None
        assert s.get_one(ProductionOrder, 2).status is OrderStatus.CANCELLED
        assert s.get_one(ChatCard, 1).status is ChatCardStatus.UNDONE
        assert s.get_one(Plan, 1).status is PlanStatus.VALIDATED
        assert s.query(Plan).filter_by(status=PlanStatus.PROPOSED).count() == 0
    assert html("chat.card.status.undone") in client.get("/plan").text


# Proposer n'écrit rien ---------------------------------
def test_refusing_the_lot_changes_nothing(client: TestClient, script: Script) -> None:
    before = rows(client)
    propose(client, script, leaves(), urgent())
    act(client, "/chat/cartes/1/refuser")
    assert rows(client) == before and followed(client)[0] == 1


@pytest.mark.parametrize(
    "change",
    [
        {**leaves(), "at": "2027-01-04T07:00"},  # aucune heure possible
        {**leaves(), "reason": "malade"},
        {"type": "rules", "text": "autre règle"},
        {"type": "punch_cancel", "punch_id": 1},
        {**stops(operation="BRODE"), "card_id": 1},  # deux cibles
        stops(),  # aucune cible
        stops(operation="BRODE", cause="paresse"),
    ],
)
def test_what_the_tool_cannot_express(
    client: TestClient, script: Script, change: dict[str, Any]
) -> None:
    result = propose(client, script, change)
    assert result["is_error"] and result["content"] == translate("fr", "chat.card.error.input")
    assert count(client, ChatCard) == 0


@pytest.mark.parametrize(
    ("changes", "key", "params"),
    [
        ([leaves("ZZ")], "chat.card.error.unknown_worker", {"worker": "FictiveZZ"}),
        ([comes()], "punch.error.already_present", {}),
        ([leaves(), comes("c06")], "chat.changes.error.twice", {}),
        ([urgent(), urgent(value=False)], "chat.changes.error.twice", {}),
        ([urgent(9)], "chat.card.error.order", {}),
        ([urgent(value=False)], "chat.changes.error.urgency_unchanged", {"order": 1}),
        (
            [wide_order(["P-ROSE"])],
            "form.error.unknown_sku",
            {"skus": "P-ROSE"},
        ),
        ([{**wide_order(), "due_date": "2027-01-03"}], "chat.card.error.past_due", {}),
        ([stops(operation="COUDRE")], "chat.card.error.operation", {"codes": "COUDRE"}),
        ([stops(card_id=99)], "blockage.error.target", {}),
        ([leaves(), stops(card_id=1)], "blockage.error.target", {}),  # coupe finie
    ],
)
def test_one_refused_change_refuses_the_whole_lot(
    client: TestClient,
    script: Script,
    changes: list[dict[str, Any]],
    key: str,
    params: dict[str, object],
) -> None:
    before = rows(client)
    result = propose(client, script, *changes)
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    assert count(client, ChatCard) == 0 and rows(client) == before


def test_shop_down_stops_only_a_foreign_reference(
    client: TestClient, script: Script, shop: FakeShop
) -> None:
    shop.available = False
    result = propose(client, script, wide_order(["P-ROSE"]))
    assert result["content"] == translate("fr", "form.error.shop_unavailable")
    result = propose(client, script, wide_order())  # références de l'article (ADR 0064)
    assert not result.get("is_error")
    assert count(client, ChatCard) == 1


def test_references_unknown_to_the_shop_are_named_and_given(
    client: TestClient, script: Script
) -> None:
    script.next = [
        use("find_skus", {"article_id": 2, "colors": ["Blanc", "rosé"], "sizes": ["46"]}),
        say("La boutique ne connaît pas le rose."),
    ]
    send(client, "En blanc et en rosé ?")
    content = script.last.messages.calls[1]["messages"][-1]["content"][0]["content"]
    rose = WIDE[0].replace("BLANC", "ROSE")
    assert json.loads(content) == {"skus": [WIDE[0], rose], "not_in_shop": ["ROSE 46"]}


# Valider ---------------------------------
def test_double_click_applies_once(client: TestClient, script: Script) -> None:
    propose(client, script, leaves())
    confirm(client)
    confirm(client)
    with db(client) as s:
        assert s.query(Punch).filter_by(kind=PunchKind.DEPARTURE).count() == 1
        assert s.query(Event).filter_by(kind="changes.applied").count() == 1


def test_stale_lot_is_recomputed_not_applied(client: TestClient, script: Script) -> None:
    propose(client, script, urgent())
    with db(client) as s:
        punch(s, "C02", PunchKind.DEPARTURE, at=T0 + timedelta(hours=2))
        punch(s, "C01", PunchKind.DEPARTURE, at=T0 + timedelta(hours=2))
        s.commit()
    confirm(client)
    with db(client) as s:
        assert s.get_one(ProductionOrder, 1).urgent is False
        first, second = s.query(ChatCard).order_by(ChatCard.id)
        assert first.status is ChatCardStatus.REPLACED
        assert second.status is ChatCardStatus.PENDING
        assert first.payload["changes"] == second.payload["changes"]
        assert first.payload["result"] != second.payload["result"]
    assert html("chat.changes.renewed") in client.get("/assistant").text
    confirm(client, 2)
    with db(client) as s:
        assert s.get_one(ProductionOrder, 1).urgent is True


def test_time_passing_does_not_make_it_stale(
    client: TestClient, script: Script, clock: Clock
) -> None:
    propose(client, script, urgent())
    clock.now += timedelta(hours=3)
    confirm(client)
    with db(client) as s:
        assert s.get_one(ChatCard, 1).status is ChatCardStatus.CONFIRMED


def test_change_already_made_by_form_closes_the_card(client: TestClient, script: Script) -> None:
    propose(client, script, leaves())
    with db(client) as s:
        punch(s, "C06", PunchKind.DEPARTURE, at=T0 + timedelta(hours=2))
        s.commit()
    confirm(client)
    with db(client) as s:
        assert s.get_one(ChatCard, 1).status is ChatCardStatus.INVALID
        assert s.query(Punch).filter_by(kind=PunchKind.DEPARTURE).count() == 1
    assert html("punch.error.not_present") in client.get("/assistant").text


# Annuler en bloc ---------------------------------
def test_undo_restores_urgency_and_blockages(client: TestClient, script: Script) -> None:
    with db(client) as s:
        open_blockage(s, BlockageCause.MACHINE, at=T0, actor="owner", operation_id=1)
        s.commit()
    release = {"type": "release", "operation": "ASSEMB", "card_id": None}
    propose(client, script, urgent(), release, stops(operation="BRODE", cause="material"))
    confirm(client)
    with db(client) as s:
        assert [(b.operation_id, b.cause.value) for b in open_blockages(s)] == [(2, "material")]
    undo(client)
    with db(client) as s:
        assert [(b.operation_id, b.cause.value) for b in open_blockages(s)] == [(1, "machine")]
        assert s.get_one(ProductionOrder, 1).urgent is False


def choose_jacket(client: TestClient) -> list[str]:
    with db(client) as s:
        place(s, T0.date(), 1, actor="owner")
        s.commit()
        return chosen_lots(s, T0.date())


def test_urgent_order_joins_the_work_chosen_for_the_day(client: TestClient, script: Script) -> None:
    before = choose_jacket(client)
    result = propose(client, script, wide_order())
    assert translate("fr", "chat.changes.effect.chosen") in result["content"]
    with db(client) as s:
        assert chosen_lots(s, T0.date()) == before  # une proposition n'enregistre rien
    confirm(client)
    with db(client) as s:
        cuts = {c.id for c in s.query(Card).filter_by(order_id=2)}
        assert len(chosen_lots(s, T0.date())) == len(before) + len(cuts)
        assert chosen_lots(s, T0.date())[0].startswith("2:")
    assert cuts <= set(followed(client)[1])
    undo(client)
    with db(client) as s:
        assert chosen_lots(s, T0.date()) == before


def test_ordinary_order_waits_to_be_chosen(client: TestClient, script: Script) -> None:
    before = choose_jacket(client)
    result = propose(client, script, {**wide_order(), "urgent": False})
    assert translate("fr", "chat.changes.effect.not_chosen") in result["content"]
    confirm(client)
    with db(client) as s:
        assert chosen_lots(s, T0.date()) == before
        assert not {c.id for c in s.query(Card).filter_by(order_id=2)} & set(followed(client)[1])


def test_undo_keeps_a_choice_the_owner_made_since(client: TestClient, script: Script) -> None:
    choose_jacket(client)
    propose(client, script, wide_order())
    confirm(client)
    with db(client) as s:
        put_back(s, T0.date(), 2, actor="owner")
        place(s, T0.date(), 1, 0, actor="owner")
        s.commit()
        chosen = chosen_lots(s, T0.date())
    undo(client)
    with db(client) as s:
        assert chosen_lots(s, T0.date()) == chosen


def test_undo_a_return_from_an_exit(client: TestClient, script: Script) -> None:
    with db(client) as s:
        punch(s, "C06", PunchKind.EXIT, at=T0 + timedelta(hours=1, minutes=30))
        s.commit()
    propose(client, script, comes())
    confirm(client)
    undo(client)
    with db(client) as s:
        worker = s.query(Worker).filter_by(code="C06").one()
        assert not is_available(s, worker, T0 + timedelta(hours=2))
        assert s.query(Card).filter_by(status=CardStatus.PAUSED).count() == 1


def test_undo_is_refused_once_work_has_moved(
    client: TestClient, script: Script, clock: Clock
) -> None:
    propose(client, script, urgent(), wide_order())
    confirm(client)
    with db(client) as s:
        cut = s.query(Card).filter_by(order_id=2).first()
        assert cut is not None
        punch(s, "C01", PunchKind.CARD_START, at=clock.now, card_id=cut.id)
        s.commit()
    assert html("chat.changes.error.undo_moved") in undo(client).text
    with db(client) as s:  # rien n'est défait à moitié
        assert s.get_one(ProductionOrder, 1).urgent is True
        assert s.get_one(ChatCard, 1).status is ChatCardStatus.CONFIRMED


def test_undo_is_refused_after_a_newer_plan(client: TestClient, script: Script) -> None:
    propose(client, script, urgent())
    confirm(client)
    client.post("/plan/proposer")
    with db(client) as s:
        newer = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one().id
    client.post(f"/plan/{newer}/valider")
    assert html("chat.changes.undo") not in client.get("/assistant").text
    assert html("chat.changes.error.undo_plan") in undo(client).text


def test_undo_proposes_a_plan_when_the_old_one_no_longer_fits(
    client: TestClient, script: Script, clock: Clock
) -> None:
    propose(client, script, urgent())
    confirm(client)
    with db(client) as s:
        _, plan = followed(client)
        worker = next(w for w in plan.values() if w != "C06")
        punch(s, worker, PunchKind.DEPARTURE, at=clock.now)
        s.commit()
    undo(client)
    with db(client) as s:
        assert s.get_one(ProductionOrder, 1).urgent is False
        assert s.query(Plan).filter_by(status=PlanStatus.VALIDATED).count() == 0
        assert s.query(Plan).filter_by(status=PlanStatus.PROPOSED).count() == 1
    assert 'action="/chat/cartes/2/confirmer"' in client.get("/assistant").text


def test_cancelled_order_is_no_longer_offered(client: TestClient, script: Script) -> None:
    propose(client, script, wide_order())
    confirm(client)
    undo(client)
    paths = ("/", "/a-faire", "/planifier", "/journee/urgence", "/journee/commandes", "/plan")
    for path in (*paths, "/envois"):
        page = client.get(path).text.split('id="chat"')[0]
        assert "Pantalon large, " not in page and WIDE[0] not in page, path
    assert html("order_status.cancelled") in client.get("/ordres").text
    assert client.get("/ordres/2").status_code == 200


# Ce que l'agent reçoit ---------------------------------
def test_agent_hears_what_the_forms_changed(client: TestClient, script: Script) -> None:
    """Vu en simulation : après « machine réparée » par formulaire, l'agent la disait en panne."""
    propose(client, script, stops(operation="BRODE"))
    confirm(client)
    with db(client) as s:
        (blockage,) = open_blockages(s)
        close_blockage(s, blockage, at=T0 + timedelta(hours=2), actor="owner")
        s.commit()
    for question in ("Où en est-on ?", "Et maintenant ?"):  # tant que la panne est racontée
        script.next = [say("Tout roule.")]
        send(client, question)
        last = script.last.messages.calls[0]["messages"][-1]["content"]
        assert "blocage levé, le travail peut reprendre : opération BRODE" in last
    assert "Fictive" not in script.last.messages.sent_text()


def test_history_keeps_facts_and_effects_not_the_whole_plan(
    client: TestClient, script: Script
) -> None:
    propose(client, script, leaves())
    script.next = [say("Oui.")]
    send(client, "Et alors ?")
    sent = script.last.messages.sent_text()
    assert translate("fr", "chat.changes.fact.absent", worker="FictiveC06") in sent
    assert "unassigned" not in sent


def test_trials_do_not_use_up_the_numbers(client: TestClient, script: Script) -> None:
    """PostgreSQL ne rend pas seul un numéro après une annulation (ADR 0048)."""
    order = wide_order(WIDE)
    for _ in range(2):
        propose(client, script, order)
        with db(client) as s:
            card = s.query(ChatCard).order_by(ChatCard.id.desc()).first()
            last = card.id
    confirm(client, last)
    with db(client) as s:
        ids = [o.id for o in s.query(ProductionOrder).order_by(ProductionOrder.id)]
        assert ids == list(range(1, len(ids) + 1))
        cards = [c.id for c in s.query(Card).order_by(Card.id)]
        assert cards == list(range(1, len(cards) + 1))


# La semaine de démo ---------------------------------
def test_the_demo_example_works_on_the_demo_week(script: Script) -> None:
    """La phrase de `docs/demo.md`, étape 5 : les nombres annoncés à l'écran sont les bons."""
    now = datetime(2027, 1, 15, 8, 0)
    app = create_app(
        database_url=database_url(),
        shop=FakeShop(dict.fromkeys(STARTING_SKUS, "active")),
        clock=lambda: now,
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        fill(s, now, play_today=False)
        for code in ("C01", "C02", "C03", "C04", "C05", "C06"):
            punch(s, code, PunchKind.ARRIVAL, at=now)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        c.post("/plan/proposer")
        with db(c) as s:
            waiting = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one().id
        c.post(f"/plan/{waiting}/valider")
        with db(c) as s:
            punch(s, "C06", PunchKind.CARD_START, at=now, card_id=66)
            punch(s, "C02", PunchKind.CARD_START, at=now, card_id=64)
            punch(s, "C02", PunchKind.CARD_END, at=now, card_id=64)
            s.commit()
        order = {**wide_order(list(WIDE_SKUS)), "article_id": 4, "due_date": "2027-01-22"}
        with db(c) as s:
            gone = {**leaves(), "worker": worker_names(s)["C06"]}
        propose(c, script, gone, order)
        with db(c) as s:
            result = s.query(ChatCard).one().payload["result"]
        assert (len(result["assigned"]), len(result["unassigned"])) == (18, 13)
        assert any("15 références × 1 = 15 pièces" in fact for fact in result["facts"])
        assert any(effect.endswith(" : 12") for effect in result["effects"])
        confirm(c)
        with db(c) as s:
            assert s.get_one(ProductionOrder, 9).urgent is True
