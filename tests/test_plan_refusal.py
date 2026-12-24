"""Refuser un plan (ADR 0050) : dire ce qui ne va pas, obtenir un autre plan, ou savoir pourquoi
c'est le même."""

from collections.abc import Iterator
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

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
    Plan,
    PlanningRules,
    PunchKind,
    Worker,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning.schemas import NO_WISH, Wishes
from atelier.planning.service import current_plan, pending_plan, set_skills, wishes_of
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner

NOW = datetime(2027, 1, 4, 8, 0)


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Deux commandes à couper ; A1 et B2 savent couper, C3 ne sait que finir."""
    app = create_app(database_url=database_url(), clock=lambda: NOW)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        fin, article = Operation(code="FIN", name="Finition"), Article(name="Robe")
        s.add_all([fin, article])
        s.flush()
        steps = [StepInput(operation_id=fin.id, estimated_seconds_per_piece=60)]
        save_tech_sheet(s, article, instructions="", steps=steps, actor="owner")
        shop = FakeShop({"R-S": "active"})
        for day in (10, 20):
            order = create_order(s, shop, article, {"R-S": 10}, date(2027, 1, day), actor="owner")
            launch_order(s, order, actor="owner")
        for code, name in (("A1", "Prénomun"), ("B2", "Prénomdeux"), ("C3", "Prénomtrois")):
            create_worker(s, code, name, actor="owner")
            maker = s.query(Worker).filter_by(code=code).one()
            set_skills(s, maker, {fin.id}, can_cut=code != "C3", actor="owner")
        punch(s, "A1", PunchKind.ARRIVAL, at=NOW)
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def db(client: TestClient) -> Session:
    session: Session = client.app_state.session_factory()  # type: ignore[attr-defined]
    return session


def arrive(client: TestClient, code: str) -> None:
    with db(client) as s:
        punch(s, code, PunchKind.ARRIVAL, at=NOW)
        s.commit()


def propose(client: TestClient) -> int:
    assert client.post("/plan/proposer").headers["location"] == "/plan"
    return waiting(client)


def waiting(client: TestClient) -> int:
    with db(client) as s:
        plan = pending_plan(s)
        assert plan is not None
        return plan.id


def refuse(client: TestClient, plan_id: int, **data: str) -> None:
    response = client.post(f"/plan/{plan_id}/refuser", data=data)
    assert (response.status_code, response.headers["location"]) == (303, "/plan")


def queues(client: TestClient) -> dict[str, list[int]]:
    """Commandes de chaque ouvrière, dans l'ordre."""
    with db(client) as s:
        plan = s.get_one(Plan, waiting(client))
        found: dict[str, list[int]] = {}
        for a in sorted(plan.assignments, key=lambda a: a.position):
            found.setdefault(a.worker.code, []).append(a.card.order_id)
        return found


def said(client: TestClient, key: str, **params: object) -> bool:
    return str(escape(translate("fr", key, **params))) in client.get("/plan").text


def test_refusing_without_a_reason_gives_the_same_plan_and_says_so(client: TestClient) -> None:
    first = propose(client)
    assert not said(client, "plan.same")
    before = queues(client)
    refuse(client, first)
    with db(client) as s:
        assert pending_plan(s) is None
    second = propose(client)
    assert queues(client) == before
    assert said(client, "plan.same") and said(client, "plan.same.none")
    assert f'href="/plan/{second}/refuser"' in client.get("/plan").text


def test_an_order_asked_first_changes_the_plan(client: TestClient) -> None:
    first = propose(client)
    assert queues(client) == {"A1": [1, 2]}
    refuse(client, first, commande="2")
    assert queues(client) == {"A1": [2, 1]}
    assert said(client, "plan.wishes.order", order=2) and not said(client, "plan.same")
    with db(client) as s:
        refused = s.query(Event).filter_by(kind="plan.rejected", entity_id=first).one()
        assert refused.payload["wish"]["first_orders"] == [2]


def test_a_spared_worker_gives_her_work_to_another(client: TestClient) -> None:
    arrive(client, "B2")
    first = propose(client)
    assert queues(client) == {"A1": [1], "B2": [2]}
    refuse(client, first, ouvriere="A1")
    assert queues(client) == {"B2": [1, 2]}


def test_a_wish_that_changes_nothing_explains_why(client: TestClient) -> None:
    before = (propose(client), queues(client))
    refuse(client, before[0], ouvriere="A1")
    assert queues(client) == before[1]
    assert said(client, "plan.same")
    assert said(client, "plan.same.worker", worker="Prénomun (A1)")


def test_wishes_add_up_then_stop_with_a_new_plan(client: TestClient) -> None:
    arrive(client, "B2")
    refuse(client, propose(client), ouvriere="A1")
    refuse(client, waiting(client), commande="2")
    assert queues(client) == {"B2": [2, 1]}
    propose(client)  # « Replanifier » repart des règles
    with db(client) as s:
        plan = pending_plan(s)
        assert plan is not None and wishes_of(s, plan) == NO_WISH
        rules = s.query(PlanningRules).one()  # aucune règle ajoutée
        assert rules.version == 1


def test_a_validated_plan_closes_the_story(client: TestClient) -> None:
    """Un refus d'avant le dernier plan validé ne compte plus."""
    refuse(client, propose(client))
    client.post(f"/plan/{propose(client)}/valider")
    with db(client) as s:
        assert current_plan(s) is not None
    propose(client)
    assert not said(client, "plan.same")


def test_the_screen_asks_one_question_at_a_time(client: TestClient) -> None:
    arrive(client, "C3")
    plan_id = propose(client)
    url = f"/plan/{plan_id}/refuser"
    page = client.get(url).text
    assert translate("fr", "plan.refuse.only") in page
    assert f"{url}?motif=commande" in page and 'name="commande"' not in page
    orders = client.get(f"{url}?motif=commande").text
    assert 'name="commande" value="1"' in orders and 'name="commande" value="2"' in orders
    workers = client.get(f"{url}?motif=ouvriere").text
    assert 'value="A1"' in workers and 'value="C3"' not in workers  # C3 n'a rien
    assert waiting(client) == plan_id  # regarder ne refuse rien
    guided = client.get(f"{url}?journee=1").text
    assert f"{url}?journee=1&amp;motif=commande" in guided or (
        f"{url}?journee=1&motif=commande" in guided
    )


def test_moved_cards_are_announced_as_lost(client: TestClient) -> None:
    arrive(client, "B2")
    plan_id = propose(client)
    note = str(escape(translate("fr", "plan.refuse.edited")))
    assert note not in client.get(f"/plan/{plan_id}/refuser").text
    with db(client) as s:
        card_id = s.query(Card).filter_by(kind=CardKind.CUTTING, order_id=1).one().id
    client.post(f"/plan/{plan_id}/affectation", data={"card_id": str(card_id), "vers": "B2"})
    assert note in client.get(f"/plan/{plan_id}/refuser").text


def test_filling_the_plan_still_spares_her(client: TestClient) -> None:
    arrive(client, "B2")
    refuse(client, propose(client), ouvriere="A1")
    with db(client) as s:
        cards = [c.id for c in s.query(Card).filter_by(status=CardStatus.TODO)]
    plan_id = waiting(client)
    for card_id in cards:
        data = {"card_id": str(card_id), "vers": "personne"}
        client.post(f"/plan/{plan_id}/affectation", data=data)
    assert queues(client) == {}
    client.post(f"/plan/{plan_id}/repartir")
    assert queues(client) == {"B2": [1, 2]}


@pytest.mark.parametrize("data", [{"commande": "99"}, {"commande": "x"}, {"ouvriere": "C3"}])
def test_an_unknown_wish_refuses_nothing(client: TestClient, data: dict[str, str]) -> None:
    plan_id = propose(client)
    assert client.post(f"/plan/{plan_id}/refuser", data=data).status_code == 422
    assert waiting(client) == plan_id


def test_a_plan_already_decided_leads_back_to_the_plan(client: TestClient) -> None:
    plan_id = propose(client)
    refuse(client, plan_id)
    assert client.get(f"/plan/{plan_id}/refuser").headers["location"] == "/plan"
    assert client.post(f"/plan/{plan_id}/refuser").status_code == 404


def test_wish_model_refuses_other_fields() -> None:
    with pytest.raises(ValueError):
        Wishes.model_validate({"fastest": True})


def test_nothing_left_to_move_is_said_before_refusing(client: TestClient) -> None:
    with db(client) as s:
        for code, order_id in (("A1", 1), ("B2", 2)):
            if code != "A1":
                punch(s, code, PunchKind.ARRIVAL, at=NOW)
            card = s.query(Card).filter_by(kind=CardKind.CUTTING, order_id=order_id).one()
            punch(s, code, PunchKind.CARD_START, at=NOW, card_id=card.id)
        s.commit()
    page = client.get(f"/plan/{propose(client)}/refuser").text
    assert str(escape(translate("fr", "plan.refuse.stuck"))) in page
    assert "motif=" not in page and 'name="meme_ouvriere"' not in page
    assert translate("fr", "plan.refuse.only") in page
