"""Travail choisi pour la journée (tâche 8.4, ADR 0042)."""

import json
from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.cutting import cutting_cards, record_cut
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    ProductionOrder,
    PunchKind,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet, set_urgent
from atelier.picks import LotKey, day_work, parse_ticket, place, put_back, put_urgent_first
from atelier.planning.agent import AgentResult, _tool_output
from atelier.planning.schemas import PlannedCard, PlanProposal, Snapshot, UnassignedCard
from atelier.planning.service import (
    ask_agent,
    build_snapshot,
    plan_by_code,
    prepare_planning,
    record_decision,
    replay_decision,
    set_skills,
)
from atelier.planning.verifier import verify
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)
NOW = T0 + timedelta(hours=1)
DAY = NOW.date()
SHOP = FakeShop({"H-S": "active", "V-M": "active"})


def _workshop(session: Session) -> tuple[ProductionOrder, ProductionOrder]:
    """Hoodie (échéance proche, trois lots faits de deux opérations) et veste (à couper)."""
    ops = [Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")]
    articles = [Article(name="Hoodie"), Article(name="Veste")]
    session.add_all([*ops, *articles])
    session.flush()
    steps = [StepInput(operation_id=op.id, estimated_seconds_per_piece=60) for op in ops]
    for article in articles:
        save_tech_sheet(session, article, instructions="", steps=steps, actor="owner")
    for code in ("A1", "B2"):
        worker = create_worker(session, code, f"Fictive{code}", actor="owner")
        set_skills(session, worker, {op.id for op in ops}, can_cut=True, actor="owner")
        punch(session, code, PunchKind.ARRIVAL, at=T0)
    first = create_order(session, SHOP, articles[0], {"H-S": 30}, date(2027, 1, 10), actor="owner")
    second = create_order(session, SHOP, articles[1], {"V-M": 10}, date(2027, 1, 20), actor="owner")
    for order in (first, second):
        launch_order(session, order, actor="owner")
    (cut,) = cutting_cards(session, first)
    cut.status = CardStatus.DONE
    record_cut(session, cut, 30, default_batch_size=10, actor="owner")
    session.flush()
    return first, second


def _plan(session: Session) -> PlanProposal:
    decision = plan_by_code(session, at=NOW, min_batches=5, actor="owner")
    assert decision.plan is not None, decision.violations
    event = session.get(Event, decision.event_id)
    assert event is not None and replay_decision(session, event.id) == []
    return PlanProposal.model_validate(event.payload["proposal"])


def _batch(session: Session, number: int) -> LotKey:
    card = session.query(Card).filter_by(kind=CardKind.BATCH, batch_number=number).first()
    assert card is not None
    return LotKey(card.order_id, CardKind.BATCH, card.variant_id, number)


def test_without_a_choice_everything_is_planned(session: Session) -> None:
    _workshop(session)
    plan = _plan(session)
    assert len(plan.assignments) == 7 and plan.unassigned == []
    assert not day_work(session, DAY).chosen


def test_a_whole_order_then_some_lots_in_the_wanted_order(session: Session) -> None:
    first, second = _workshop(session)
    place(session, DAY, second.id, actor="owner")
    place(session, DAY, _batch(session, 3), actor="owner")
    place(session, DAY, _batch(session, 1), 1, actor="owner")
    work = day_work(session, DAY)
    assert [(o.id, lot.number) for o, lot in work.picked] == [
        (second.id, None),
        (first.id, 1),
        (first.id, 3),
    ]
    assert [(o.id, [lot.number for lot in lots]) for o, lots in work.waiting] == [(first.id, [2])]

    plan = _plan(session)
    cards = {c.id: c for c in session.query(Card)}
    # La veste passe devant, malgré son échéance plus lointaine.
    assert cards[plan.assignments[0].card_id].order_id == second.id
    held = [cards[u.card_id] for u in plan.unassigned if u.held]
    assert {c.batch_number for c in held} == {2} and len(held) == 2
    assert {u.reason for u in plan.unassigned} == {translate("fr", "plan.reason.not_chosen")}

    put_back(session, DAY, first.id, actor="owner")
    assert [o.id for o, _ in day_work(session, DAY).picked] == [second.id]
    put_back(session, DAY, second.id, actor="owner")
    assert not day_work(session, DAY).chosen and _plan(session).unassigned == []


def test_choice_is_for_one_day(session: Session) -> None:
    _, second = _workshop(session)
    place(session, DAY, second.id, actor="owner")
    assert build_snapshot(session, NOW, min_batches=5).chosen
    assert not build_snapshot(session, NOW + timedelta(days=1), min_batches=5).chosen


def test_lots_of_a_chosen_cut_are_chosen(session: Session) -> None:
    _, second = _workshop(session)
    place(session, DAY, second.id, actor="owner")
    (cut,) = cutting_cards(session, second)
    cut.status = CardStatus.DONE
    record_cut(session, cut, 10, batch_sizes=[6, 4], default_batch_size=10, actor="owner")
    assert [lot.number for _, lot in day_work(session, DAY).picked] == [1, 2]
    snapshot = build_snapshot(session, NOW, min_batches=5)
    assert all(not snapshot.set_aside(c) for c in snapshot.cards if c.order_id == second.id)


def test_started_work_is_never_put_aside(session: Session) -> None:
    first, second = _workshop(session)
    card = session.query(Card).filter_by(kind=CardKind.BATCH, batch_number=2).first()
    assert card is not None
    punch(session, "A1", PunchKind.CARD_START, at=T0, card_id=card.id)
    place(session, DAY, second.id, actor="owner")
    plan = _plan(session)
    assert card.id in {a.card_id for a in plan.assignments}


def test_an_urgent_order_goes_before_the_choice(session: Session) -> None:
    first, second = _workshop(session)
    put_urgent_first(session, DAY, second.id, actor="owner")
    assert not day_work(session, DAY).chosen  # rien de choisi : les règles suffisent
    place(session, DAY, first.id, actor="owner")
    set_urgent(session, second, True, actor="owner")
    put_urgent_first(session, DAY, second.id, actor="owner")
    assert [o.id for o, _ in day_work(session, DAY).picked][:2] == [second.id, first.id]


def test_unknown_or_finished_tickets_are_refused(session: Session) -> None:
    first, _ = _workshop(session)
    for card in session.query(Card).filter_by(order_id=first.id, kind=CardKind.BATCH):
        card.status = CardStatus.DONE
    session.flush()
    for ticket in (first.id, 99, _batch(session, 1)):
        with pytest.raises(LookupError):
            place(session, DAY, ticket, actor="owner")
    for text in ("x", "1:batch", "1:rien:2:3"):
        with pytest.raises(ValueError):
            parse_ticket(text)
    key = _batch(session, 2)
    assert parse_ticket(key.text) == key


def test_agent_plans_only_the_chosen_work_and_cannot_hold_a_card(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'agent ne voit ni le choix ni les cartes écartées ; le code les ajoute à son plan."""
    _, second = _workshop(session)
    place(session, DAY, second.id, actor="owner")
    planning = prepare_planning(session, at=NOW, min_batches=5, actor="owner")
    assert "choice" not in _tool_output("list_cards", planning.snapshot)
    (cut,) = cutting_cards(session, second)
    sent: list[Snapshot] = []

    def agent(_client: object, *, snapshot: Snapshot, **_: object) -> AgentResult:
        sent.append(snapshot)
        return AgentResult(proposal=None, error="refusal", steps=1)

    monkeypatch.setattr("atelier.planning.service.run_agent", agent)
    ask_agent(object(), planning, model="m", max_steps=1)  # type: ignore[arg-type]
    assert [c.id for c in sent[0].cards] == [cut.id]

    def proposal(*unassigned: UnassignedCard) -> AgentResult:
        done = [PlannedCard(card_id=cut.id, worker_code="A1", position=0)]
        return AgentResult(
            proposal=PlanProposal(
                assignments=[] if unassigned else done, unassigned=list(unassigned)
            ),
            error=None,
            steps=1,
        )

    def record(result: AgentResult) -> object:
        return record_decision(session, planning, result, model="m", max_steps=3, actor="owner")

    accepted = record(proposal())
    assert accepted.plan is not None  # type: ignore[attr-defined]
    held = [u for u in accepted.plan.unassigned if u["held"]]  # type: ignore[attr-defined]
    assert len(held) == 6
    refused = record(proposal(UnassignedCard(card_id=cut.id, reason="plus tard", held=True)))
    assert [v.code for v in refused.violations] == ["forgotten"]  # type: ignore[attr-defined]


def test_only_the_mark_lets_a_card_wait(session: Session) -> None:
    _workshop(session)
    snapshot = build_snapshot(session, NOW, min_batches=5)
    ids = [c.id for c in snapshot.cards]

    def codes(held: bool) -> set[str]:
        rows = [UnassignedCard(card_id=i, reason="", held=held) for i in ids]
        return {v.code for v in verify(snapshot, PlanProposal(assignments=[], unassigned=rows))}

    assert codes(True) == set()
    assert codes(False) == {"forgotten"}


# Écran ---------------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(
        database_url=database_url(), clock=lambda: NOW, replan_check_seconds=None, shop=SHOP
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _workshop(s)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.factory = app.state.session_factory  # type: ignore[attr-defined]
        yield c


def _put(client: TestClient, **fields: object):  # type: ignore[no-untyped-def]
    return client.post("/planifier/placer", data={k: str(v) for k, v in fields.items()})


def test_choosing_on_screen_then_preparing_the_plan(client: TestClient) -> None:
    page = client.get("/planifier").text
    assert str(escape(translate("fr", "choose.everything"))) in page
    assert _put(client, ticket=2).headers["location"] == "/planifier"
    lot = _put(client, ticket="1:batch:1:3", ouverte=1)
    assert lot.headers["location"] == "/planifier?ouverte=1"
    page = client.get("/planifier?ouverte=1").text
    assert '<details class="lots" open>' in page
    assert str(escape(translate("fr", "choose.summary", count=2))) in page
    _put(client, ticket="1:batch:1:3", rang=0)
    with client.factory() as s:  # type: ignore[attr-defined]
        assert [lot.number for _, lot in day_work(s, DAY).picked] == [3, None]
        event = s.query(Event).filter_by(kind="day.work_chosen").order_by(Event.id.desc()).first()
        assert json.dumps(event.payload) == '{"lots": ["1:batch:1:3", "2:cutting:2:"]}'
    assert client.post("/plan/proposer").status_code == 303
    assert str(escape(translate("fr", "plan.reason.not_chosen"))) in client.get("/plan").text
    _put(client, ticket=2, vers="dehors")
    _put(client, ticket="1:batch:1:3", vers="dehors")
    assert str(escape(translate("fr", "choose.everything"))) in client.get("/planifier").text


@pytest.mark.parametrize(
    "fields", [{}, {"ticket": "x"}, {"ticket": 99}, {"ticket": 2, "rang": "a"}]
)
def test_a_wrong_ticket_shows_the_list_again(client: TestClient, fields: dict[str, object]) -> None:
    response = _put(client, **fields)
    assert response.status_code == 422
    assert str(escape(translate("fr", "choose.error"))) in response.text


def test_choosing_names_no_worker(client: TestClient) -> None:
    _put(client, ticket=1)
    main = client.get("/planifier").text.split("<main", 1)[1].split("</main>", 1)[0]
    assert "Fictive" not in main and "A1" not in main
