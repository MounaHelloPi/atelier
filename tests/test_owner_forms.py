"""Commande urgente et présence corrigée par formulaire, sans agent (tâche 7.4)."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Card,
    CardStatus,
    CorrectionAction,
    Event,
    Operation,
    OrderStatus,
    Plan,
    PlanSource,
    PlanStatus,
    ProductionOrder,
    Punch,
    PunchCorrection,
    PunchKind,
    Worker,
)
from atelier.orders import StepInput, create_article, create_order, launch_order, save_tech_sheet
from atelier.planning.service import pending_plan, set_skills
from atelier.punching import create_worker, current_card, is_available, punch
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)
FORM = {"content-type": "application/x-www-form-urlencoded"}


class Clock:
    now = T0

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _no_agent() -> object:
    raise AssertionError("aucun formulaire n'appelle l'agent")


@pytest.fixture
def client(clock: Clock) -> Iterator[TestClient]:
    shop = FakeShop({"P-46": "active", "H-M": "active"})
    app = create_app(
        database_url=database_url(),
        shop=shop,
        clock=clock,
        agent_client=_no_agent,  # type: ignore[arg-type]
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        sewing = Operation(code="ASM", name="Assemblage")
        s.add(sewing)
        s.flush()
        for code in ("C01", "C02"):
            worker = create_worker(s, code, f"Fictive{code}", actor="test")
            set_skills(s, worker, {sewing.id}, can_cut=True, actor="test")
        for sku, days in (("H-M", 5), ("P-46", 9)):
            article = create_article(s, f"Article {sku}", actor="test")
            step = StepInput(operation_id=sewing.id, estimated_seconds_per_piece=600)
            save_tech_sheet(s, article, instructions="", steps=[step], actor="test")
            due = (T0 + timedelta(days=days)).date()
            launch_order(
                s, create_order(s, shop, article, {sku: 10}, due, actor="test"), actor="test"
            )
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.factory = app.state.session_factory  # type: ignore[attr-defined]
        yield c


def db(client: TestClient) -> Session:
    return client.factory()  # type: ignore[attr-defined,no-any-return]


def post(client: TestClient, url: str, **fields: str):  # type: ignore[no-untyped-def]
    return client.post(url, content=urlencode(fields), headers=FORM)


def presence(client: TestClient, code: str, value: str):  # type: ignore[no-untyped-def]
    with db(client) as s:
        pk = s.query(Worker.id).filter_by(code=code).scalar()
    return post(client, f"/journee/equipe/{pk}/presence", present=value)


def available(client: TestClient, code: str, at: datetime) -> bool:
    with db(client) as s:
        return is_available(s, s.query(Worker).filter_by(code=code).one(), at)


def validated(client: TestClient) -> dict[int, tuple[str, int]]:
    with db(client) as s:
        plan = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one()
        assert plan.source is PlanSource.CODE
        pk = plan.id
    assert client.post(f"/plan/{pk}/valider").status_code == 303
    with db(client) as s:
        plan = s.get(Plan, pk)
        assert plan is not None and plan.status is PlanStatus.VALIDATED
        return {a.card_id: (a.worker.code, a.position) for a in plan.assignments}


# Présence ----------------------------------------------------------------------------
def test_present_in_one_click_is_a_traced_arrival(client: TestClient) -> None:
    assert presence(client, "C01", "oui").headers["location"] == "/journee/equipe"
    assert available(client, "C01", T0)
    with db(client) as s:
        p = s.query(Punch).one()
        assert (p.kind, p.at) == (PunchKind.ARRIVAL, T0)
        correction = s.query(PunchCorrection).one()
        assert correction.action is CorrectionAction.ADD
        assert correction.reason == translate("fr", "correction.one_click")
        actors = {e.actor for e in s.query(Event).filter(Event.kind.like("punch.%"))}
        assert actors == {"owner"}


def test_absent_in_one_click_pauses_her_batch(client: TestClient, clock: Clock) -> None:
    presence(client, "C01", "oui")
    with db(client) as s:
        card_id = s.query(Card.id).order_by(Card.id).limit(1).scalar()
        punch(s, "C01", PunchKind.CARD_START, at=T0, card_id=card_id)
        s.commit()
    clock.now = T0 + timedelta(hours=1)
    assert presence(client, "C01", "non").status_code == 303
    assert not available(client, "C01", clock.now)
    with db(client) as s:
        card = s.get(Card, card_id)
        assert card is not None and card.status is CardStatus.PAUSED


def test_present_ends_an_exit_and_resumes_the_batch(client: TestClient, clock: Clock) -> None:
    presence(client, "C01", "oui")
    with db(client) as s:
        card_id = s.query(Card.id).order_by(Card.id).limit(1).scalar()
        punch(s, "C01", PunchKind.CARD_START, at=T0, card_id=card_id)
        punch(s, "C01", PunchKind.EXIT, at=T0 + timedelta(minutes=5))
        s.commit()
    clock.now = T0 + timedelta(minutes=20)
    assert translate("fr", "day.team.out") in client.get("/journee/equipe").text
    assert presence(client, "C01", "oui").status_code == 303
    assert available(client, "C01", clock.now)
    with db(client) as s:
        running = current_card(s, s.query(Worker).filter_by(code="C01").one())
        assert running is not None and running.id == card_id


@pytest.mark.parametrize("value", ["non", "", "peut-être"])
def test_refused_presence_writes_nothing(client: TestClient, value: str) -> None:
    assert presence(client, "C01", value).status_code == 422
    with db(client) as s:
        assert s.query(Punch).count() == s.query(PunchCorrection).count() == 0


def test_a_double_click_records_one_arrival(client: TestClient) -> None:
    presence(client, "C01", "oui")
    assert presence(client, "C01", "oui").status_code == 422
    with db(client) as s:
        assert s.query(Punch).count() == 1


# Commande urgente ----------------------------------------------------------------------
def test_urgent_is_traced_once_and_can_be_removed(client: TestClient) -> None:
    for value in ("oui", "oui", "non"):
        assert post(client, "/journee/ordres/2/urgence", urgent=value).status_code == 303
    with db(client) as s:
        order = s.get(ProductionOrder, 2)
        assert order is not None and order.urgent is False
        events = s.query(Event).filter_by(kind="order.urgency_changed").order_by(Event.id)
        assert [(e.entity_id, e.actor, e.payload) for e in events] == [
            (2, "owner", {"urgent": True}),
            (2, "owner", {"urgent": False}),
        ]


def test_urgent_refusals(client: TestClient) -> None:
    assert post(client, "/journee/ordres/99/urgence", urgent="oui").status_code == 404
    assert post(client, "/journee/ordres/2/urgence").status_code == 422
    with db(client) as s:
        order = s.get(ProductionOrder, 2)
        assert order is not None
        order.status = OrderStatus.DONE
        s.commit()
    assert post(client, "/journee/ordres/2/urgence", urgent="oui").status_code == 422
    with db(client) as s:
        assert s.query(Event).filter_by(kind="order.urgency_changed").count() == 0


def test_urgent_from_the_order_page(client: TestClient) -> None:
    for value, shown in (("oui", "day.orders.not_urgent_of"), ("non", "day.orders.make_urgent_of")):
        answer = post(client, "/ordres/2/urgence", urgent=value)
        assert (answer.status_code, answer.headers["location"]) == (303, "/ordres/2")
        assert str(escape(translate("fr", shown, order=2))) in client.get("/ordres/2").text
    assert post(client, "/ordres/99/urgence", urgent="oui").status_code == 404
    assert post(client, "/ordres/2/urgence").status_code == 422
    with db(client) as s:
        order = s.get(ProductionOrder, 2)
        assert order is not None
        order.status = OrderStatus.DONE
        s.commit()
    assert "/ordres/2/urgence" not in client.get("/ordres/2").text
    assert post(client, "/ordres/2/urgence", urgent="oui").status_code == 422


# Parcours --------------------------------------------------------------------------------
def test_urgency_absence_and_new_plan_without_the_agent(client: TestClient) -> None:
    presence(client, "C01", "oui")
    presence(client, "C02", "oui")
    client.post("/plan/proposer")
    before = validated(client)
    assert {worker for worker, _ in before.values()} == {"C01", "C02"}

    post(client, "/journee/ordres/2/urgence", urgent="oui")
    label = str(escape(translate("fr", "day.orders.not_urgent")))
    assert label in client.get("/journee/commandes").text
    review = str(escape(translate("fr", "plan.review")))
    assert review not in client.get("/ouvrieres").text
    presence(client, "C02", "non")
    # Le plan suivi n'est plus possible : un bouton l'ouvre, sans le travail de celle qui part.
    for url in ("/ouvrieres", "/journee/equipe"):
        assert review in client.get(url).text
    client.post("/plan/changer")
    with db(client) as s:
        draft = pending_plan(s)
        assert draft is not None and {a.worker.code for a in draft.assignments} == {"C01"}
        assert draft.unassigned
    client.post("/plan/proposer")
    after = validated(client)
    with db(client) as s:
        by_order = {c.order_id: c.id for c in s.query(Card)}
    assert {worker for worker, _ in after.values()} == {"C01"}
    assert after[by_order[2]][1] < after[by_order[1]][1]
