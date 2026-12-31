"""La journée, de l'atelier vide au plan validé : ouvrières, nouvelle commande, plan."""

import re
from collections.abc import Iterator
from datetime import date, datetime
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
    Card,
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
from atelier.punching import punch
from atelier.shop import FakeShop
from tests.database import database_url
from tests.fake_anthropic import FakeClient, Response, submit
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
NOW = datetime(2027, 1, 4, 8, 0)
SHOP = {"H-S": "active", "H-M": "active"}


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
        database_url=database_url(),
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
    assert go(client, "/ouvrieres", *fields).startswith("/ouvrieres?ajoutee=")


def arrive(client: TestClient, code: str = "C01") -> None:
    with client.factory() as s:  # type: ignore[attr-defined]
        punch(s, code, PunchKind.ARRIVAL, at=NOW)
        s.commit()


def add_article(client: TestClient) -> str:
    url = go(client, "/ordres/nouveau/articles", ("name", "Hoodie"))
    assert re.fullmatch(r"/ordres/nouveau/articles/\d+", url)
    steps = [
        *[("operation_id", ""), ("new_operation", "Assemblage"), ("minutes", "10")],
        *[("operation_id", ""), ("new_operation", "Finition"), ("minutes", "5")],
        *[("operation_id", ""), ("new_operation", ""), ("minutes", "")],
    ]
    assert go(client, f"{url}/fiche", *steps) == url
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


# Parcours ------------------------------------------------------------------------------
def test_from_an_empty_database_to_a_validated_plan_without_the_menu(
    client: TestClient, script: Script
) -> None:
    """Chaque adresse ouverte est donnée par l'écran précédent, hors du menu."""

    def hero(url: str) -> bool:
        return f'class="action big" href="{url}"' in client.get("/").text

    home = client.get("/").text
    assert 'href="/ouvrieres"' in home.split("<main", 1)[1]
    assert says(home, "setup.title")

    page = client.get("/ouvrieres").text
    assert 'action="/ouvrieres"' in page
    add_worker(client)
    page = client.get("/ouvrieres").text
    assert "FictiveC01" in page and says(page, "day.team.not_arrived")
    assert hero("/machines")  # la suite pour un atelier vide
    arrive(client)

    assert 'href="/articles"' in client.get("/").text.split("<main", 1)[1]
    assert 'href="/ordres/nouveau"' in client.get("/ordres").text
    assert 'action="/ordres/nouveau/articles"' in client.get("/ordres/nouveau").text
    article = add_article(client)
    assert f'href="{article}"' in client.get("/ordres/nouveau").text
    assert f'action="{article}/pieces"' in client.get(article).text
    due = go(client, f"{article}/pieces", ("sku", "H-S"), ("quantity", 10))
    assert due == f"{article}/date?sku=H-S&quantity=10&due_date="
    assert f'action="{article}/commande"' in client.get(due).text
    launched = order(client, article).headers["location"]
    assert launched == "/a-faire?commande=1"
    assert says(client.get(launched).text, "todo.launched", order=1)

    assert hero("/planifier")
    with client.factory() as s:  # type: ignore[attr-defined]
        (cut,) = s.query(Card).all()
        card_id = cut.id
    script.next = [submit([(card_id, "C01", 0)])]
    page = client.get("/plan").text
    assert 'action="/plan/proposer"' in page
    assert go(client, "/plan/proposer") == "/plan"
    page = client.get("/plan").text
    assert 'action="/plan/1/valider"' in page
    assert go(client, "/plan/1/valider") == "/plan"

    page = client.get("/plan").text
    assert says(page, "day.plan.done")
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Plan).one().status is PlanStatus.VALIDATED
    assert says(client.get("/").text, "home.hero.ready")


def test_the_day_is_ready_only_when_nothing_is_left(client: TestClient) -> None:
    ready_for_plan(client)
    fields = [("card_id", 1), ("worker_code", "C01"), ("position", "")]
    go(client, "/plan/manuel", *fields)
    go(client, "/plan/1/valider")
    assert says(client.get("/plan").text, "day.plan.done")

    with client.factory() as s:  # type: ignore[attr-defined]
        article = s.query(Article).one()
        create_order(s, FakeShop(SHOP), article, {"H-S": 5}, date(2027, 1, 20), actor="owner")
        s.commit()
    page = client.get("/plan").text  # une commande attend d'être lancée
    assert not says(page, "day.plan.done") and says(page, "day.plan.left")
    assert says(page, "day.plan.left_decisions", count=1)
    assert not says(page, "day.plan.left_unassigned", count=0)


def test_the_day_is_not_ready_when_work_has_nobody(client: TestClient) -> None:
    ready_for_plan(client)
    with client.factory() as s:  # type: ignore[attr-defined]
        s.query(Worker).one().can_cut = False
        s.commit()
    go(client, "/plan/proposer")
    go(client, "/plan/1/valider")
    page = client.get("/plan").text
    assert says(page, "day.plan.left_unassigned", count=1) and not says(page, "day.plan.done")


def test_the_plan_can_be_made_by_hand(client: TestClient) -> None:
    ready_for_plan(client)
    assert 'href="/plan/manuel"' in client.get("/plan").text
    manual = client.get("/plan/manuel").text
    assert 'action="/plan/manuel"' in manual
    fields = [("card_id", 1), ("worker_code", "C01"), ("position", "")]
    assert go(client, "/plan/manuel", *fields) == "/plan"
    assert go(client, "/plan/1/valider") == "/plan"


def test_a_refused_plan_is_not_shown_and_the_form_stays_open(client: TestClient) -> None:
    ready_for_plan(client)
    response = post(client, "/plan/manuel", ("card_id", 1), ("worker_code", "ZZ"), ("position", ""))
    assert response.status_code == 422
    assert 'action="/plan/manuel"' in response.text
    page = client.get("/plan").text
    assert "/valider" not in page


# Équipe --------------------------------------------------------------------------------
def test_worker_added_with_a_new_skill_then_changed(client: TestClient) -> None:
    add_worker(client, "C01", ("new_operation", "Broderie"))
    with client.factory() as s:  # type: ignore[attr-defined]
        op = s.query(Operation).one()
        assert (op.code, op.name) == ("BRODERIE", "Broderie")
        worker = s.query(Worker).one()
        assert worker.can_cut and s.query(Skill).one().operation_id == op.id
        worker_id = worker.id
    url = f"/ouvrieres/{worker_id}"
    assert go(client, url, ("new_operation", "")) == "/ouvrieres"
    with client.factory() as s:  # type: ignore[attr-defined]
        assert not s.query(Worker).one().can_cut and s.query(Skill).count() == 0
    assert post(client, url, ("operation_id", 999)).status_code == 422


def test_only_the_chosen_worker_is_open(client: TestClient) -> None:
    """Lien « Voir son savoir-faire » d'une carte de l'assistant."""
    add_worker(client, "C01")
    add_worker(client, "C02")
    page = client.get("/ouvrieres?ouverte=2").text
    first, second = page.split('id="ouvriere-1"')[1].split('id="ouvriere-2"')
    assert '<details class="fallback" open>' not in first
    assert '<details class="fallback" open>' in second.split("</li>")[0]


def test_same_first_name_is_refused_with_the_reason(client: TestClient) -> None:
    go(client, "/ouvrieres", ("code", "C01"), ("first_name", "Zoé"))
    again = [("code", "C02"), ("first_name", "zoe")]
    response = post(client, "/ouvrieres", *again)
    assert response.status_code == 422 and says(response.text, "workers.error.same_name")


def test_refused_worker_keeps_what_was_typed_and_writes_nothing(client: TestClient) -> None:
    response = post(
        client,
        "/ouvrieres",
        *[("code", "?"), ("first_name", "Fictive"), ("new_operation", "Broderie")],
    )
    assert response.status_code == 422
    assert says(response.text, "workers.error")
    assert 'value="Fictive"' in response.text and 'value="Broderie"' in response.text
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Worker).count() == 0 and s.query(Operation).count() == 0


def test_a_free_code_is_suggested(client: TestClient) -> None:
    assert 'value="C01"' in client.get("/ouvrieres").text
    add_worker(client, "C01")
    assert 'value="C02"' in client.get("/ouvrieres").text


# Commandes -----------------------------------------------------------------------------
def test_article_needs_a_name_and_one_operation(client: TestClient) -> None:
    empty = [("operation_id", ""), ("new_operation", ""), ("minutes", "")]
    no_name = post(client, "/ordres/nouveau/articles", ("name", " "))
    assert no_name.status_code == 422 and says(no_name.text, "form.error.article_name")
    sheet = go(client, "/ordres/nouveau/articles", ("name", "Hoodie")) + "/fiche"
    no_step = post(client, sheet, *empty)
    assert no_step.status_code == 422 and says(no_step.text, "day.error.no_step")
    half = [("operation_id", ""), ("new_operation", "Couture"), ("minutes", "")]
    no_time = post(client, sheet, *half)
    assert no_time.status_code == 422 and says(no_time.text, "day.error.step")
    assert 'value="Couture"' in no_time.text
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Operation).count() == 0


def test_article_without_a_sheet_asks_for_its_steps_first(client: TestClient) -> None:
    with client.factory() as s:  # type: ignore[attr-defined]
        s.add(Article(name="Veste"))
        s.commit()
    page = client.get("/ordres/nouveau/articles/1").text
    assert 'action="/ordres/nouveau/articles/1/fiche"' in page and "/1/pieces" not in page
    step = [("operation_id", ""), ("new_operation", "Assemblage"), ("minutes", "1")]
    assert go(client, "/ordres/nouveau/articles/1/fiche", *step) == "/ordres/nouveau/articles/1"
    assert (
        'action="/ordres/nouveau/articles/1/pieces"'
        in client.get("/ordres/nouveau/articles/1").text
    )


def test_order_errors_say_what_to_do_and_keep_the_form(client: TestClient) -> None:
    url = add_article(client)
    unknown = order(client, url, "H-XXL")
    assert unknown.status_code == 422
    assert says(unknown.text, "form.error.unknown_reference", skus="H-XXL")
    assert says(unknown.text, "day.article.reference_help")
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


def test_work_nobody_knows_is_announced(client: TestClient) -> None:
    add_worker(client, "C01")
    order(client, add_article(client))
    page = client.get("/ordres").text
    assert says(page, "day.orders.unknown_work", names="Assemblage, Finition")
    assert 'href="/ouvrieres"' in page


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


def test_a_forgotten_date_keeps_the_other_date_open(client: TestClient) -> None:
    url = add_article(client)
    pieces = [("sku", "H-S"), ("quantity", 5), ("due_date", "autre")]
    response = post(client, f"{url}/commande", *pieces, ("other_date", ""))
    assert response.status_code == 422 and says(response.text, "form.error.due_date")
    assert re.search(r'value="autre" required checked', response.text)


def test_many_pieces_are_confirmed_before_the_launch(client: TestClient) -> None:
    url = add_article(client)
    pieces = [("sku", "H-S"), ("quantity", 300), ("sku", "H-M"), ("quantity", 200)]
    assert 'name="many"' not in client.get(f"{url}/date?sku=H-S&quantity=499").text
    assert 'name="many"' in client.get(f"{url}/date?sku=H-S&quantity=500").text
    fields = [*pieces, ("due_date", "2027-01-20")]
    refused = post(client, f"{url}/commande", *fields)
    assert refused.status_code == 422 and says(refused.text, "form.error.many", count=500)
    changed = post(client, f"{url}/commande", *fields, ("many", 600))  # un autre total
    assert changed.status_code == 422
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(ProductionOrder).count() == 0
    assert go(client, f"{url}/commande", *fields, ("many", 500))


def test_a_huge_quantity_is_refused_on_the_pieces_screen(client: TestClient) -> None:
    url = add_article(client)
    response = post(client, f"{url}/pieces", ("sku", "H-S"), ("quantity", 99999999999))
    assert response.status_code == 422 and says(response.text, "form.error.too_many", max=10_000)


def test_an_added_worker_is_confirmed_and_a_taken_code_is_named(client: TestClient) -> None:
    fields = [("code", "C01"), ("first_name", "Amel"), ("can_cut", "on")]
    page = client.get(go(client, "/ouvrieres", *fields)).text
    assert says(page, "workers.added", name="Amel", code="C01")
    taken = post(client, "/ouvrieres", ("code", "c01"), ("first_name", "Sonia"))
    assert taken.status_code == 422 and says(taken.text, "workers.error.code_taken")
    assert 'value="Sonia"' in taken.text


# Avancement ----------------------------------------------------------------------------
def test_plan_must_be_done_again_when_the_workshop_changed(client: TestClient) -> None:
    ready_for_plan(client)
    go(client, "/plan/manuel", ("card_id", 1), ("worker_code", "C01"), ("position", ""))
    go(client, "/plan/1/valider")

    def plan_done() -> bool:
        with client.factory() as s:  # type: ignore[attr-defined]
            return build_day(s, NOW, min_batches=5).plan_ready

    assert plan_done()
    order(client, "/ordres/nouveau/articles/1")  # une coupe de plus, absente du plan
    assert not plan_done()


def test_a_plan_is_not_asked_when_it_would_be_useless(client: TestClient, script: Script) -> None:
    page = client.get("/plan").text
    assert "/plan/proposer" not in page and 'href="/ouvrieres"' in page
    add_worker(client)
    arrive(client)
    page = client.get("/plan").text
    assert "/plan/proposer" not in page and says(page, "day.plan.no_card")


def test_unknown_ids_are_not_found(client: TestClient) -> None:
    assert client.get("/ordres/nouveau/articles/99").status_code == 404
    for url in (
        "/ouvrieres/99",
        "/ordres/nouveau/articles/99/commande",
        "/ordres/99/lancer",
    ):
        assert post(client, url).status_code == 404


def test_operation_is_reused_by_name_and_gets_a_free_code(session: Session) -> None:
    first = ensure_operation(session, "Piqûre à plat", actor="owner")
    assert first.code == "PIQUREAP"
    assert ensure_operation(session, " piqure  à PLAT ", actor="owner").id == first.id
    other = ensure_operation(session, "Piqûre appliquée", actor="owner")
    assert other.code == "PIQUREAP2"
