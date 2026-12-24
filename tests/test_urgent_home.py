"""Urgence depuis l'accueil, lots terminés dans le plan, premier affichage simultané."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import event

from atelier.db import create_all, make_engine, make_session_factory
from atelier.i18n import translate
from atelier.models import (
    Card,
    CardStatus,
    Event,
    OrderStatus,
    Plan,
    PlanningRules,
    PlanStatus,
    ProductionOrder,
)
from atelier.planning.service import active_rules
from tests.database import database_url
from tests.test_owner_forms import client, clock, db, post, presence, validated

__all__ = ["client", "clock"]  # fixtures reprises des formulaires


def text(key: str, **params: object) -> str:
    return str(escape(translate("fr", key, **params)))


def urgent_events(client: TestClient) -> int:
    with db(client) as s:
        return s.query(Event).filter_by(kind="order.urgency_changed").count()


# Urgence ---------------------------------------------------------------------------------
def test_three_clicks_from_home_to_the_validated_plan(client: TestClient) -> None:
    presence(client, "C01", "oui")
    # Clic 1 : « Urgence ».
    assert 'href="/journee/urgence"' in client.get("/").text
    page = client.get("/journee/urgence").text
    assert "Article H-M" in page and "Article P-46" in page
    # Clic 2 : la commande. Elle est notée et le plan est déjà proposé.
    answer = post(client, "/journee/urgence", order_id="2")
    assert answer.status_code == 303
    shown = client.get(answer.headers["location"]).text
    assert text("day.urgent.noted", article="Article P-46", order=2) in shown
    assert text("day.urgent.validate") in shown
    with db(client) as s:
        plan = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one()
        order = s.get(ProductionOrder, 2)
        assert order is not None and order.urgent
    assert f'action="/plan/{plan.id}/valider?journee=1"' in shown
    # Clic 3 : valider.
    with db(client) as s:
        by_order = {c.order_id: c.id for c in s.query(Card)}
    after = validated(client)
    assert after[by_order[2]][1] < after[by_order[1]][1]


def test_urgency_is_kept_when_nobody_is_there_yet(client: TestClient) -> None:
    answer = post(client, "/journee/urgence", order_id="2")
    shown = client.get(answer.headers["location"]).text
    assert text("day.urgent.noted", article="Article P-46", order=2) in shown
    assert text("day.urgent.validate") not in shown
    assert text("day.plan.nobody") in shown
    assert urgent_events(client) == 1
    with db(client) as s:
        assert s.query(Plan).count() == 0


def test_an_older_proposal_is_not_presented_as_the_new_plan(client: TestClient) -> None:
    presence(client, "C01", "oui")
    client.post("/plan/proposer")
    presence(client, "C01", "non")
    answer = post(client, "/journee/urgence", order_id="2")
    shown = client.get(answer.headers["location"]).text
    assert text("day.urgent.noted", article="Article P-46", order=2) in shown
    assert text("day.urgent.validate") not in shown


@pytest.mark.parametrize("order_id", ["", "abc", "99"])
def test_unknown_order_is_404(client: TestClient, order_id: str) -> None:
    assert post(client, "/journee/urgence", order_id=order_id).status_code == 404
    assert urgent_events(client) == 0


def test_only_launched_unfinished_orders_can_be_chosen(client: TestClient) -> None:
    with db(client) as s:
        order = s.get(ProductionOrder, 2)
        assert order is not None
        order.status = OrderStatus.DONE
        s.commit()
    assert "Article P-46" not in client.get("/journee/urgence").text
    assert post(client, "/journee/urgence", order_id="2").status_code == 404


def test_notice_needs_an_order_really_urgent(client: TestClient) -> None:
    page = client.get("/journee/plan?urgente=2").text
    assert text("day.urgent.noted", article="Article P-46", order=2) not in page


# Lots terminés ---------------------------------------------------------------------------
@pytest.mark.parametrize("url", ["/plan", "/journee/plan"])
def test_finished_card_is_marked_in_the_plan(client: TestClient, url: str) -> None:
    presence(client, "C01", "oui")
    client.post("/plan/proposer")
    validated(client)
    badge = f'<small class="note">{text("plan.card.done")}</small>'
    assert badge not in client.get(url).text
    with db(client) as s:
        card = s.query(Card).order_by(Card.id).first()
        assert card is not None
        card.status = CardStatus.DONE
        s.commit()
    assert client.get(url).text.count(badge) == 1


# Deux écrans à la fois -------------------------------------------------------------------
def test_two_screens_can_create_the_rules_at_the_same_time(tmp_path: Path) -> None:
    """Sur une base neuve, un autre écran enregistre les règles entre la lecture et l'écriture."""
    engine = make_engine(database_url(tmp_path / "neuve.db"))
    create_all(engine)
    factory = make_session_factory(engine)
    with factory() as late:

        @event.listens_for(late, "before_flush", once=True)
        def other_screen(*_: object) -> None:
            with factory() as first:
                active_rules(first, actor="owner")
                first.commit()

        assert active_rules(late, actor="owner").version == 1
        late.commit()
    with factory() as s:
        assert s.query(PlanningRules).count() == 1
        assert s.query(Event).filter_by(kind="rules.activated").count() == 1
    engine.dispose()
