"""Démarche guidée « Préparer ma journée » (tâche 3.10, ADR 0031)."""

import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.day import build_day, ensure_operation
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Blockage,
    Card,
    Incident,
    Operation,
    OrderStatus,
    Plan,
    PlanStatus,
    ProductionOrder,
    PunchKind,
    Skill,
    Variant,
    Worker,
)
from atelier.orders import create_order
from atelier.planning.incidents import SUBMIT_INCIDENT
from atelier.punching import punch
from atelier.shop import FakeShop
from tests.fake_anthropic import FakeClient, Response, connection_error, submit, tool_use
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
NOW = datetime(2027, 1, 4, 8, 0)
SHOP = {"H-S": "active", "H-M": "active"}
STEPS = ["/journee/equipe", "/journee/commandes", "/journee/soucis", "/journee/plan"]


class Script:
    def __init__(self) -> None:
        self.next: list[Response | Exception] = []
        self.clients: list[FakeClient] = []

    def __call__(self) -> FakeClient:
        self.clients.append(FakeClient(*self.next))
        return self.clients[-1]


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script) -> Iterator[TestClient]:
    app = create_app(
        database_url="sqlite://",
        shop=FakeShop(SHOP),
        clock=lambda: NOW,
        agent_client=script,
        replan_check_seconds=None,
    )
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.factory = app.state.session_factory  # type: ignore[attr-defined]
        yield c


def post(client: TestClient, url: str, *fields: tuple[str, object]):  # type: ignore[no-untyped-def]
    return client.post(url, content=urlencode(list(fields)), headers=FORM)


def go(client: TestClient, url: str, *fields: tuple[str, object]) -> str:
    response = post(client, url, *fields)
    assert response.status_code == 303, response.text
    return str(response.headers["location"])


def says(page: str, key: str, **params: object) -> bool:
    return str(escape(translate("fr", key, **params))) in page


def add_worker(client: TestClient, code: str = "C01", *more: tuple[str, object]) -> None:
    fields = [("code", code), ("first_name", f"Fictive{code}"), ("can_cut", "on"), *more]
    assert go(client, "/journee/equipe", *fields) == "/journee/equipe"


def arrive(client: TestClient, code: str = "C01") -> None:
    with client.factory() as s:  # type: ignore[attr-defined]
        punch(s, code, PunchKind.ARRIVAL, at=NOW)
        s.commit()


def add_article(client: TestClient) -> str:
    url = go(
        client,
        "/journee/articles",
        ("name", "Hoodie"),
        *[("operation_id", ""), ("new_operation", "Assemblage"), ("minutes", "10")],
        *[("operation_id", ""), ("new_operation", "Finition"), ("minutes", "5")],
        *[("operation_id", ""), ("new_operation", ""), ("minutes", "")],
    )
    assert re.fullmatch(r"/journee/articles/\d+", url)
    return url


def order(client: TestClient, url: str, sku: str = "H-S", quantity: object = 10):  # type: ignore[no-untyped-def]
    return post(
        client,
        f"{url}/commande",
        *[("sku", sku), ("quantity", quantity), ("sku", ""), ("quantity", "")],
        ("due_date", "2027-01-20"),
    )


def ready_for_plan(client: TestClient) -> None:
    add_worker(client)
    arrive(client)
    assert order(client, add_article(client)).status_code == 303
    assert go(client, "/journee/soucis/aucun") == "/journee"


# Parcours ------------------------------------------------------------------------------
def test_from_an_empty_database_to_a_validated_plan_without_the_menu(
    client: TestClient, script: Script
) -> None:
    """Chaque adresse ouverte est donnée par l'écran précédent, hors du menu."""

    def next_step() -> str:
        return str(client.get("/journee").headers["location"])

    home = client.get("/").text
    assert 'href="/journee/equipe"' in home.split("<main", 1)[1]
    assert says(home, "home.hero.team.act")

    assert next_step() == "/journee/equipe"
    page = client.get("/journee/equipe").text
    assert 'action="/journee/equipe"' in page
    add_worker(client)
    page = client.get("/journee/equipe").text
    assert "FictiveC01" in page and says(page, "day.team.not_arrived")
    assert 'href="/pointage"' in page.split("<main", 1)[1]
    assert next_step() == "/journee/equipe"  # personne n'est encore arrivé
    arrive(client)

    assert next_step() == "/journee/commandes"
    assert 'action="/journee/articles"' in client.get("/journee/commandes").text
    article = add_article(client)
    assert f'href="{article}"' in client.get("/journee/nouvelle-commande").text
    assert f'action="{article}/pieces"' in client.get(article).text
    due = go(client, f"{article}/pieces", ("sku", "H-S"), ("quantity", 10))
    assert due == f"{article}/date?sku=H-S&quantity=10&due_date="
    assert f'action="{article}/commande"' in client.get(due).text
    launched = order(client, article).headers["location"]
    assert launched == "/a-faire?commande=1"
    assert says(client.get(launched).text, "todo.launched", order=1)

    assert next_step() == "/journee/soucis"
    assert 'action="/journee/soucis/aucun"' in client.get("/journee/soucis").text
    assert go(client, "/journee/soucis/aucun") == "/journee"

    assert next_step() == "/journee/plan"
    with client.factory() as s:  # type: ignore[attr-defined]
        (cut,) = s.query(Card).all()
        card_id = cut.id
    script.next = [submit([(card_id, "C01", 0)])]
    page = client.get("/journee/plan").text
    assert 'action="/plan/proposer?journee=1"' in page
    assert go(client, "/plan/proposer?journee=1") == "/journee/plan"
    page = client.get("/journee/plan").text
    assert 'action="/plan/1/valider?journee=1"' in page
    assert go(client, "/plan/1/valider?journee=1") == "/journee/plan"

    page = client.get("/journee/plan").text
    assert says(page, "day.plan.done")
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Plan).one().status is PlanStatus.VALIDATED
    assert says(client.get("/").text, "home.hero.ready")
    assert next_step() == "/journee/plan"


def test_the_plan_can_be_made_by_hand(client: TestClient) -> None:
    ready_for_plan(client)
    assert 'href="/plan/manuel?journee=1"' in client.get("/journee/plan").text
    manual = client.get("/plan/manuel?journee=1").text
    assert 'action="/plan/manuel?journee=1"' in manual
    assert 'href="/journee/plan"' in manual
    fields = [("card_id", 1), ("worker_code", "C01"), ("position", "")]
    assert go(client, "/plan/manuel?journee=1", *fields) == "/journee/plan"
    assert go(client, "/plan/1/valider?journee=1") == "/journee/plan"


def test_a_refused_plan_is_not_shown_and_the_guide_stays_open(client: TestClient) -> None:
    ready_for_plan(client)
    response = post(
        client, "/plan/manuel?journee=1", ("card_id", 1), ("worker_code", "ZZ"), ("position", "")
    )
    assert response.status_code == 422
    assert 'action="/plan/manuel?journee=1"' in response.text
    page = client.get("/journee/plan").text
    assert "/valider" not in page


def test_ordinary_plan_screen_is_unchanged(client: TestClient) -> None:
    ready_for_plan(client)
    assert "journee=1" not in client.get("/plan").text
    fields = [("card_id", 1), ("worker_code", "C01"), ("position", "")]
    assert go(client, "/plan/manuel", *fields) == "/plan"


# Équipe --------------------------------------------------------------------------------
def test_worker_added_with_a_new_skill_then_changed(client: TestClient) -> None:
    add_worker(client, "C01", ("new_operation", "Broderie"))
    with client.factory() as s:  # type: ignore[attr-defined]
        op = s.query(Operation).one()
        assert (op.code, op.name) == ("BRODERIE", "Broderie")
        worker = s.query(Worker).one()
        assert worker.can_cut and s.query(Skill).one().operation_id == op.id
        worker_id = worker.id
    url = f"/journee/equipe/{worker_id}"
    assert go(client, url, ("new_operation", "")) == "/journee/equipe"
    with client.factory() as s:  # type: ignore[attr-defined]
        assert not s.query(Worker).one().can_cut and s.query(Skill).count() == 0


def test_refused_worker_keeps_what_was_typed_and_writes_nothing(client: TestClient) -> None:
    response = post(
        client,
        "/journee/equipe",
        *[("code", "?"), ("first_name", "Fictive"), ("new_operation", "Broderie")],
    )
    assert response.status_code == 422
    assert says(response.text, "workers.error")
    assert 'value="Fictive"' in response.text and 'value="Broderie"' in response.text
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Worker).count() == 0 and s.query(Operation).count() == 0


def test_a_free_code_is_suggested(client: TestClient) -> None:
    assert 'value="C01"' in client.get("/journee/equipe").text
    add_worker(client, "C01")
    assert 'value="C02"' in client.get("/journee/equipe").text


# Commandes -----------------------------------------------------------------------------
def test_article_needs_a_name_and_one_operation(client: TestClient) -> None:
    empty = [("operation_id", ""), ("new_operation", ""), ("minutes", "")]
    no_step = post(client, "/journee/articles", ("name", "Hoodie"), *empty)
    assert no_step.status_code == 422 and says(no_step.text, "day.error.no_step")
    assert 'value="Hoodie"' in no_step.text
    half = [("operation_id", ""), ("new_operation", "Couture"), ("minutes", "")]
    no_time = post(client, "/journee/articles", ("name", "Hoodie"), *half)
    assert no_time.status_code == 422 and says(no_time.text, "day.error.step")
    assert 'value="Couture"' in no_time.text
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Article).count() == 0 and s.query(Operation).count() == 0


def test_article_without_a_sheet_asks_for_its_steps_first(client: TestClient) -> None:
    with client.factory() as s:  # type: ignore[attr-defined]
        s.add(Article(name="Veste"))
        s.commit()
    page = client.get("/journee/articles/1").text
    assert 'action="/journee/articles/1/fiche"' in page and "/1/pieces" not in page
    step = [("operation_id", ""), ("new_operation", "Assemblage"), ("minutes", "1")]
    assert go(client, "/journee/articles/1/fiche", *step) == "/journee/articles/1"
    assert 'action="/journee/articles/1/pieces"' in client.get("/journee/articles/1").text


def test_order_errors_say_what_to_do_and_keep_the_form(client: TestClient) -> None:
    url = add_article(client)
    unknown = order(client, url, "H-XXL")
    assert unknown.status_code == 422
    assert says(unknown.text, "form.error.unknown_sku", skus="H-XXL")
    assert says(unknown.text, "day.orders.sku_help")
    assert 'value="H-XXL"' in unknown.text and 'value="2027-01-20"' in unknown.text
    missing = order(client, url, "H-S", "")
    assert missing.status_code == 422
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(ProductionOrder).count() == 0


def test_past_due_date_is_refused_in_the_guide_too(client: TestClient) -> None:
    url = add_article(client)
    response = post(
        client,
        f"{url}/commande",
        *[("sku", "H-S"), ("quantity", "10")],
        ("due_date", "2027-01-03"),
    )
    assert response.status_code == 422
    assert says(response.text, "form.error.past_due")
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(ProductionOrder).count() == 0


def test_known_variant_left_empty_is_ignored(client: TestClient) -> None:
    url = add_article(client)
    assert order(client, url).status_code == 303
    assert 'value="H-S"' in client.get(url).text
    response = post(
        client,
        f"{url}/commande",
        *[("sku", "H-S"), ("quantity", ""), ("sku", "H-M"), ("quantity", "5")],
        ("due_date", "2027-01-20"),
    )
    assert response.status_code == 303
    with client.factory() as s:  # type: ignore[attr-defined]
        last = s.query(ProductionOrder).order_by(ProductionOrder.id.desc()).first()
        assert [(line.variant.sku, line.quantity) for line in last.lines] == [("H-M", 5)]
        assert last.status is OrderStatus.LAUNCHED


def test_draft_is_launched_from_the_guide(client: TestClient) -> None:
    add_article(client)
    with client.factory() as s:  # type: ignore[attr-defined]
        article = s.query(Article).one()
        create_order(s, FakeShop(SHOP), article, {"H-S": 5}, date(2027, 1, 20), actor="owner")
        s.commit()
    assert 'action="/journee/ordres/1/lancer"' in client.get("/journee/commandes").text
    assert go(client, "/journee/ordres/1/lancer") == "/journee/commandes"
    assert post(client, "/journee/ordres/1/lancer").status_code == 422  # déjà lancé


def test_work_nobody_knows_is_announced(client: TestClient) -> None:
    add_worker(client, "C01")
    order(client, add_article(client))
    page = client.get("/journee/commandes").text
    assert says(page, "day.orders.unknown_work", names="Assemblage, Finition")
    assert 'href="/journee/equipe"' in page


def test_pieces_are_checked_before_the_date_is_asked(client: TestClient) -> None:
    url = add_article(client)
    empty = post(client, f"{url}/pieces", ("sku", ""), ("quantity", ""))
    assert empty.status_code == 422 and says(empty.text, "form.error.quantity")
    unknown = post(client, f"{url}/pieces", ("sku", "H-XXL"), ("quantity", 5))
    assert unknown.status_code == 422 and 'value="H-XXL"' in unknown.text
    assert client.get(f"{url}/date").headers["location"] == url  # sans pièces, on recommence
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Variant).count() == 0  # rien n'est enregistré avant la fin


def test_another_date_is_written_by_hand(client: TestClient) -> None:
    url = add_article(client)
    pieces = [("sku", "H-S"), ("quantity", 5), ("due_date", "autre")]
    past = post(client, f"{url}/commande", *pieces, ("other_date", "2027-01-03"))
    assert past.status_code == 422 and says(past.text, "form.error.past_due")
    assert 'value="2027-01-03"' in past.text and 'name="sku" value="H-S"' in past.text
    assert go(client, f"{url}/commande", *pieces, ("other_date", "2027-01-13"))
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(ProductionOrder).one().due_date == date(2027, 1, 13)


# Soucis --------------------------------------------------------------------------------
def test_blockage_is_declared_then_lifted_from_the_guide(client: TestClient) -> None:
    ready_for_plan(client)
    url = "/journee/soucis/blocage"
    fields = [("target", "operation:1"), ("cause", "machine")]
    assert go(client, url, *fields) == "/journee/soucis"
    page = client.get("/journee/soucis").text
    assert 'action="/journee/soucis/blocages/1/lever"' in page
    again = post(client, url, *fields)
    assert again.status_code == 422 and says(again.text, "blockage.error.already")
    assert go(client, "/journee/soucis/blocages/1/lever") == "/journee/soucis"
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Blockage).one().closed_at == NOW


def test_incident_is_read_answered_and_planned_inside_the_guide(
    client: TestClient, script: Script
) -> None:
    ready_for_plan(client)
    reading = {"reformulation": "Le fil manque.", "questions": ["Jusqu'à quand ?"]}
    script.next = [Response(content=[tool_use(SUBMIT_INCIDENT, reading)])]
    fields = [("text", "Plus de fil")]
    assert go(client, "/journee/soucis/imprevu", *fields) == "/journee/soucis"
    page = client.get("/journee/soucis").text
    assert "Le fil manque." in page
    assert 'action="/imprevus/1/plan?journee=1"' in page
    assert go(client, "/imprevus/1/plan?journee=1", ("answer", "")).startswith(
        "/journee/soucis?erreur="
    )
    script.next = [submit([(1, "C01", 0)])]
    answer = [("answer", "Demain")]
    assert go(client, "/imprevus/1/plan?journee=1", *answer) == "/journee/plan"
    assert "/plan/1/valider?journee=1" in client.get("/journee/plan").text


def test_incident_survives_an_agent_failure(client: TestClient, script: Script) -> None:
    script.next = [connection_error()]
    assert go(client, "/journee/soucis/imprevu", ("text", "Plus de fil")) == "/journee/soucis"
    page = client.get("/journee/soucis").text
    assert "Plus de fil" in page and says(page, "incident.not_read")
    assert 'action="/imprevus/1/lecture?journee=1"' in page


def test_incident_with_a_first_name_is_refused(client: TestClient, script: Script) -> None:
    add_worker(client)
    response = post(client, "/journee/soucis/imprevu", ("text", "FictiveC01 est malade"))
    assert response.status_code == 422 and says(response.text, "incident.error.name")
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Incident).count() == 0
    assert script.clients == []


# Avancement ----------------------------------------------------------------------------
def test_progress_comes_from_the_database(client: TestClient) -> None:
    ready_for_plan(client)
    with client.factory() as s:  # type: ignore[attr-defined]
        day = build_day(s, NOW, min_batches=5)
        assert [step.done for step in day.steps] == [True, True, True, False]
        assert day.next_step is not None and day.next_step.key == "plan"
        # Le lendemain, la question du jour est posée à nouveau.
        tomorrow = build_day(s, NOW + timedelta(days=1), min_batches=5)
        assert not {x.key: x.done for x in tomorrow.steps}["issues"]
    page = client.get("/journee/plan").text
    assert page.count(str(escape(translate("fr", "day.state.done")))) >= 3
    assert 'aria-current="step"' in page


def test_plan_must_be_done_again_when_the_workshop_changed(client: TestClient) -> None:
    ready_for_plan(client)
    go(client, "/plan/manuel", ("card_id", 1), ("worker_code", "C01"), ("position", ""))
    go(client, "/plan/1/valider")

    def plan_done() -> bool:
        with client.factory() as s:  # type: ignore[attr-defined]
            return build_day(s, NOW, min_batches=5).steps[-1].done

    assert plan_done()
    order(client, "/journee/articles/1")  # une coupe de plus, absente du plan
    assert not plan_done()


def test_a_plan_is_not_asked_when_it_would_be_useless(client: TestClient, script: Script) -> None:
    page = client.get("/journee/plan").text
    assert "/plan/proposer" not in page and 'href="/journee/equipe"' in page
    add_worker(client)
    arrive(client)
    page = client.get("/journee/plan").text
    assert "/plan/proposer" not in page and says(page, "day.plan.no_card")


@pytest.mark.parametrize("path", STEPS)
def test_every_step_links_to_the_others_and_shows_no_figure(client: TestClient, path: str) -> None:
    page = client.get(path)
    assert page.status_code == 200
    main = page.text.split("<main", 1)[1].split("</main>", 1)[0]
    for other in STEPS:
        assert f'href="{other}"' in main
    assert 'id="chat"' in page.text


def test_unknown_ids_are_not_found(client: TestClient) -> None:
    assert client.get("/journee/articles/99").status_code == 404
    for url in (
        "/journee/equipe/99",
        "/journee/articles/99/commande",
        "/journee/ordres/99/lancer",
        "/journee/soucis/blocages/99/lever",
    ):
        assert post(client, url).status_code == 404


def test_operation_is_reused_by_name_and_gets_a_free_code(session: Session) -> None:
    first = ensure_operation(session, "Piqûre à plat", actor="owner")
    assert first.code == "PIQUREAP"
    assert ensure_operation(session, " piqure  à PLAT ", actor="owner").id == first.id
    other = ensure_operation(session, "Piqûre appliquée", actor="owner")
    assert other.code == "PIQUREAP2"
