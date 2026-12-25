"""Dire à l'assistant ce qui ne va pas dans un plan (ADR 0055) : mêmes demandes que l'écran."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atelier.chat.service import conversation
from atelier.i18n import translate
from atelier.models import (
    Card,
    CardKind,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    ChatMessage,
    Event,
    Plan,
    PlanningRules,
    PlanStatus,
    PunchKind,
)
from atelier.planning.schemas import NO_WISH
from atelier.planning.service import pending_plan, set_skills, wishes_of
from atelier.punching import create_worker, punch
from tests.test_chat import T0, act, db, say, send, use
from tests.test_chat_planning import Scripts, ask_plan, client, html, script, tool_result

__all__ = ["client", "script"]  # fixtures partagées


NAMES = {"A1": "Amel", "B2": "Zohra"}


def second_worker(client: TestClient) -> None:
    with db(client) as s:
        worker = create_worker(s, "B2", "Zohra", actor="owner")
        set_skills(s, worker, set(), can_cut=True, actor="owner")
        punch(s, "B2", PunchKind.ARRIVAL, at=T0)
        s.commit()


def refuse(
    client: TestClient,
    script: Scripts,
    *,
    orders: list[int] | None = None,
    workers: list[str] | None = None,
    same: bool = False,
) -> None:
    """`workers` : codes ; l'assistant, lui, écrit les prénoms."""
    wish = {
        "first_orders": orders or [],
        "spared_workers": [NAMES.get(code, code) for code in workers or []],
        "same_worker": same,
    }
    script.next = [use("refuse_plan", wish), say("Je demande un autre plan.")]
    send(client, "Ce plan ne va pas", "/plan")


def holders(client: TestClient) -> list[str]:
    with db(client) as s:
        plan = pending_plan(s)
        assert plan is not None
        return [a.worker.code for a in plan.assignments]


def last_text(client: TestClient) -> str:
    with db(client) as s:
        return s.query(ChatMessage).order_by(ChatMessage.id.desc()).first().text


def test_a_reason_in_words_gives_a_plan_that_follows_it(
    client: TestClient, script: Scripts
) -> None:
    second_worker(client)
    ask_plan(client, script)
    (first,) = holders(client)
    refuse(client, script, workers=[first])
    assert len(script.clients) == 2  # un appel par message : le plan est refait par le code
    assert holders(client) == [{"A1": "B2", "B2": "A1"}[first]]
    assert translate("fr", "plan.wishes.worker", worker=NAMES[first]) in last_text(client)
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.REJECTED
        refused = s.query(Event).filter_by(kind="plan.rejected", entity_id=1).one()
        assert refused.actor == "owner"
        assert refused.payload["wish"]["spared_workers"] == [first]
        cards = [c.status for c in s.query(ChatCard).order_by(ChatCard.id)]
        assert cards == [ChatCardStatus.REPLACED, ChatCardStatus.PENDING]
        assert s.query(PlanningRules).one().version == 1  # aucune règle ajoutée
    act(client, "/chat/cartes/2/confirmer")
    with db(client) as s:
        assert s.get(Plan, 2).status is PlanStatus.VALIDATED


def test_the_wish_stops_with_the_next_plan(client: TestClient, script: Scripts) -> None:
    second_worker(client)
    ask_plan(client, script)
    refuse(client, script, workers=holders(client))
    ask_plan(client, script)
    with db(client) as s:
        plan = pending_plan(s)
        assert plan is not None and wishes_of(s, plan) == NO_WISH


def test_a_plan_that_cannot_change_says_why(client: TestClient, script: Scripts) -> None:
    ask_plan(client, script)
    refuse(client, script, workers=["A1"])  # seule à savoir couper
    same = translate("fr", "plan.same")
    assert last_text(client) == f"{same} {translate('fr', 'plan.same.worker', worker='Amel')}"


def test_the_reason_goes_back_to_the_agent(client: TestClient, script: Scripts) -> None:
    ask_plan(client, script)
    refuse(client, script, workers=["A1"])
    with db(client) as s:
        last = s.query(ChatMessage).order_by(ChatMessage.id.desc()).first()
        asked = ChatMessage(at=T0, author=last.author, text="Et là ?", screen="/plan")
        s.add(asked)
        s.flush()
        sent = str(conversation(s, asked, at=T0, locale="fr"))
        assert translate("fr", "plan.same.worker", worker="Amel") in sent


@pytest.mark.parametrize(
    ("wish", "key", "params"),
    [
        ({}, "chat.refusal.error.empty", {}),
        ({"orders": [99]}, "chat.refusal.error.order", {"orders": "99"}),
        ({"workers": ["Lina"]}, "chat.card.error.unknown_worker", {"worker": "Lina"}),
    ],
)
def test_an_unclear_wish_refuses_nothing(
    client: TestClient,
    script: Scripts,
    wish: dict[str, list[int] | list[str]],
    key: str,
    params: dict[str, str],
) -> None:
    ask_plan(client, script)
    refuse(client, script, **wish)  # type: ignore[arg-type]
    result = tool_result(script)
    assert result["is_error"] and result["content"] == translate("fr", key, **params)
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.PROPOSED


def test_without_a_waiting_plan_nothing_is_refused(client: TestClient, script: Scripts) -> None:
    refuse(client, script, workers=["A1"])
    assert tool_result(script)["content"] == translate("fr", "chat.card.error.no_plan")


def test_moved_cards_are_never_lost_without_warning(client: TestClient, script: Scripts) -> None:
    second_worker(client)
    ask_plan(client, script)
    (first,) = holders(client)
    other = {"A1": "B2", "B2": "A1"}[first]
    with db(client) as s:
        card_id = s.query(Card).filter_by(kind=CardKind.CUTTING).one().id
    client.post("/plan/1/affectation", data={"card_id": str(card_id), "vers": other})
    refuse(client, script, workers=[other])
    assert tool_result(script)["content"] == translate("fr", "chat.refusal.error.edited")
    assert holders(client) == [other]


def test_the_plan_of_a_lot_is_not_mistaken_for_another(client: TestClient, script: Scripts) -> None:
    client.post("/plan/proposer")  # un plan plus ancien attend sur son écran
    change = {"type": "urgency", "order_id": 1, "urgent": True}
    script.next = [use("propose_changes", {"changes": [change]}), say("Voici.")]
    send(client, "La commande 1 devient urgente")
    with db(client) as s:
        assert s.query(ChatCard).one().kind is ChatCardKind.CHANGES
    refuse(client, script, workers=["A1"])
    assert tool_result(script)["content"] == translate("fr", "chat.refusal.error.lot")
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.PROPOSED


def test_a_plan_decided_meanwhile_is_not_refused(
    client: TestClient, script: Scripts, monkeypatch: pytest.MonkeyPatch
) -> None:
    ask_plan(client, script)
    monkeypatch.setattr("atelier.chat.plans.pending_plan", lambda _session: None)
    refuse(client, script, workers=["A1"])
    assert html("chat.card.error.no_plan") in client.get("/assistant").text
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.PROPOSED


def test_a_worker_who_left_meanwhile_changes_nothing(
    client: TestClient, script: Scripts, monkeypatch: pytest.MonkeyPatch
) -> None:
    second_worker(client)
    ask_plan(client, script)
    script_answer = script.__class__.__call__

    def leaves(self: Scripts) -> object:
        made = script_answer(self)
        create = made.messages.create

        def late(**kwargs: object) -> object:
            if len(made.messages.calls) == 1:  # après l'outil, avant la réponse
                with db(client) as s:
                    punch(s, "B2", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
                    s.commit()
            return create(**kwargs)

        made.messages.create = late  # type: ignore[method-assign, assignment]
        return made

    monkeypatch.setattr(script.__class__, "__call__", leaves)
    refuse(client, script, workers=["B2"])
    assert last_text(client) == translate("fr", "chat.refusal.error.moved")
    with db(client) as s:
        assert s.get(Plan, 1).status is PlanStatus.PROPOSED
