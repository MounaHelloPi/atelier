"""Accueil et socle de l'interface (tâche 3.7, ADR 0027)."""

import hashlib
import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.cutting import cutting_cards, record_cut
from atelier.db import create_all
from atelier.garments import garment
from atelier.home import Decision, build_home
from atelier.i18n import translate
from atelier.lots import orders_with_lots
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    CardKind,
    Incident,
    IncidentStatus,
    Operation,
    ProductionOrder,
    PunchKind,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning.schemas import PlannedCard, PlanProposal
from atelier.planning.service import manual_plan, set_skills
from atelier.punching import create_worker, punch
from atelier.shipments import validate_shipment
from atelier.shop import FakeShop
from tests.owner import login_owner

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "src" / "atelier" / "templates"
STATIC = ROOT / "src" / "atelier" / "static"
T0 = datetime(2027, 1, 4, 8, 0)
NOW = T0 + timedelta(hours=2)
HTMX = "htmx-2.0.11.min.js"
HTMX_SHA256 = "d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717"


def _draft(session: Session) -> ProductionOrder:
    asm = Operation(code="ASM", name="Assemblage")
    article = Article(name="Hoodie")
    session.add_all([asm, article])
    session.flush()
    step = StepInput(operation_id=asm.id, estimated_seconds_per_piece=60)
    save_tech_sheet(session, article, instructions="", steps=[step], actor="owner")
    worker = create_worker(session, "A1", "Amel", actor="owner")
    set_skills(session, worker, {asm.id}, can_cut=True, actor="owner")
    create_worker(session, "B2", "Absente", actor="owner")
    shop = FakeShop({"H-S": "active"})
    return create_order(session, shop, article, {"H-S": 20}, date(2027, 1, 10), actor="owner")


def _work(session: Session, card: Card, minutes: int) -> None:
    start = T0 + timedelta(minutes=minutes)
    punch(session, "A1", PunchKind.CARD_START, at=start, card_id=card.id)
    punch(session, "A1", PunchKind.CARD_END, at=start + timedelta(minutes=5), card_id=card.id)


def _batches(session: Session) -> list[Card]:
    return session.query(Card).filter_by(kind=CardKind.BATCH).order_by(Card.id).all()


def _decisions(session: Session) -> list[str]:
    return [d.kind for d in build_home(session, NOW).decisions]


def test_empty_workshop(session: Session) -> None:
    home = build_home(session, NOW)
    assert home.team == [] and home.decisions == []


def test_decisions_follow_the_order_until_the_shipment(session: Session) -> None:
    order = _draft(session)
    assert build_home(session, NOW).decisions == [
        Decision("launch", f"/ordres/{order.id}", {"order": order.id, "article": "Hoodie"})
    ]
    launch_order(session, order, actor="owner")
    assert _decisions(session) == []

    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    (cut,) = cutting_cards(session, order)
    _work(session, cut, 1)
    (decision,) = build_home(session, NOW).decisions
    assert (decision.kind, decision.url) == ("cut", f"/ordres/{order.id}/coupe")

    record_cut(session, cut, 20, default_batch_size=10, actor="owner")
    assert _decisions(session) == []
    first, second = _batches(session)
    _work(session, first, 10)
    view = build_home(session, NOW)
    assert [d.kind for d in view.decisions] == ["ship"]
    (work,) = orders_with_lots(session)
    assert (work.ready, work.total, work.percent) == (10, 20, 50)

    validate_shipment(session, order, actor="owner")  # gardé en attente, pas encore envoyé
    assert _decisions(session) == ["resend"]
    assert second.id != first.id


def test_pending_plan_and_incident_are_decisions(session: Session) -> None:
    order = _draft(session)
    launch_order(session, order, actor="owner")
    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    (cut,) = cutting_cards(session, order)
    proposal = PlanProposal(
        assignments=[PlannedCard(card_id=cut.id, worker_code="A1", position=0)], unassigned=[]
    )
    manual_plan(session, proposal, at=NOW, min_batches=5, actor="owner")
    for status in (IncidentStatus.READ, IncidentStatus.PLANNED):
        session.add(Incident(at=NOW, day=NOW.date(), text="Panne", status=status, questions=["?"]))
    session.flush()
    assert _decisions(session) == ["plan", "incident"]


def test_team_shows_present_workers_only(session: Session) -> None:
    _draft(session)
    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    assert [row.first_name for row in build_home(session, NOW).team] == ["Amel"]


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url="sqlite://", clock=lambda: NOW, replan_check_seconds=None)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _draft(s)
        punch(s, "A1", PunchKind.ARRIVAL, at=T0)
        s.commit()
    with TestClient(app) as c:
        login_owner(c)
        yield c


def test_home_asks_one_question_then_shows_the_decisions(client: TestClient) -> None:
    main = client.get("/").text.split("<main", 1)[1].split("</main>", 1)[0]
    assert "Lundi 4 janvier" in main
    # Un seul bouton plein : le brouillon n'est pas encore du travail à répartir.
    assert main.count('class="action big"') == 1
    assert str(escape(translate("fr", "home.hero.order"))) in main
    assert "Hoodie, commande 1" in main and translate("fr", "decision.act.launch") in main
    assert 'href="/ordres/1"' in main
    # Ni prénom ni code : l'accueil parle du travail.
    assert "Amel" not in main and "A1" not in main


def test_home_question_follows_the_day(client: TestClient) -> None:
    def question() -> str:
        page = client.get("/").text
        keys = ("team", "order", "choose", "validate", "ready")
        shown = [k for k in keys if str(escape(translate("fr", f"home.hero.{k}.act"))) in page]
        (key,) = shown
        return key

    factory = client.app.state.session_factory  # type: ignore[attr-defined]
    assert question() == "order"
    with factory() as s:
        launch_order(s, s.get_one(ProductionOrder, 1), actor="owner")
        s.commit()
    assert question() == "choose"
    client.post("/plan/proposer")
    assert question() == "validate"
    client.post("/plan/1/valider")
    assert question() == "ready"
    with factory() as s:
        punch(s, "A1", PunchKind.DEPARTURE, at=NOW)
        s.commit()
    assert question() == "team"


def test_home_shows_three_decisions_then_a_link_to_all(client: TestClient) -> None:
    factory = client.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as s:
        for number in range(3):
            s.add(ProductionOrder(article_id=1, due_date=date(2027, 1, 11 + number)))
        s.commit()
    main = client.get("/").text.split("<main", 1)[1]
    assert main.count("row line decision") == 3
    assert str(escape(translate("fr", "home.all_decisions", count=4))) in main


def test_message_from_home_opens_the_conversation(client: TestClient) -> None:
    page = client.get("/").text
    assert 'name="screen" value="/assistant"' in page and 'id="chat"' not in page
    for screen in ("/assistant", "/"):
        answer = client.post(
            "/chat", data={"screen": screen, "text": "Bonjour"}, follow_redirects=False
        )
        assert answer.headers["location"] == "/assistant#chat"
    assert "Bonjour" in client.get("/assistant").text


@pytest.mark.parametrize(
    ("name", "shape"),
    [
        ("Veste brodée", "jacket"),
        ("Hoodie molleton", "hoodie"),
        ("PANTALON large", "trousers"),
        ("Écharpe", "shirt"),
    ],
)
def test_garment_drawing_follows_the_name(name: str, shape: str) -> None:
    assert garment(name) == shape


def test_home_refreshes_itself_without_a_dedicated_route(client: TestClient) -> None:
    page = client.get("/").text
    assert 'hx-get="/" hx-select="#today"' in page


def test_htmx_is_the_checked_file_from_the_repository(client: TestClient) -> None:
    assert f'<script src="/static/{HTMX}" defer></script>' in client.get("/").text
    content = client.get(f"/static/{HTMX}").content
    assert hashlib.sha256(content).hexdigest() == HTMX_SHA256
    assert (STATIC / "htmx-LICENSE.txt").exists()
    assert '"static/*"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_htmx_never_evaluates_text(client: TestClient) -> None:
    page = client.get("/").text
    assert '"allowEval":false' in page and '"selfRequestsOnly":true' in page


def test_templates_work_without_javascript_and_load_nothing_outside() -> None:
    for tpl in TEMPLATES.glob("*.html"):
        source = tpl.read_text(encoding="utf-8")
        assert not re.search(r"https?://|['\"]//", source), tpl.name
        assert "|safe" not in source.replace(" ", ""), tpl.name
        assert not re.search(r"\son\w+=", source), tpl.name
        for form in re.findall(r"<form[^>]*>", source):
            assert 'method="post"' in form and "action=" in form, (tpl.name, form)


# Couleurs ------------------------------------------------------------------------------
def _css() -> str:
    return (STATIC / "atelier.css").read_text(encoding="utf-8")


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_colors_are_named_once() -> None:
    root, rest = _css().split("}", 1)
    assert "--accent:" in root
    assert re.findall(r"#[0-9a-fA-F]{3,6}\b(?=[^{}]*;)", rest) == []


@pytest.mark.parametrize(
    ("text", "background", "minimum"),
    [
        ("ink", "paper", 4.5),
        ("ink", "card", 4.5),
        ("soft-ink", "paper", 4.5),
        ("soft-ink", "muted", 4.5),
        ("accent", "paper", 4.5),
        ("accent-ink", "accent", 4.5),
        ("danger", "danger-bg", 4.5),
        ("ok", "ok-bg", 4.5),
        ("warn", "warn-bg", 4.5),
        ("lilac-ink", "lilac-bg", 4.5),
        ("lilac-ink", "muted", 4.5),  # menu survolé
        ("accent-ink", "lilac-ink", 4.5),  # bouton survolé
        ("accent", "muted", 4.5),
        ("ok", "card", 4.5),
        ("done", "card", 3.0),  # avancement
        ("soft-ink", "card", 4.5),
        ("line", "card", 3.0),  # bord d'un champ
        ("focus", "paper", 3.0),
    ],
)
def test_contrast(text: str, background: str, minimum: float) -> None:
    colors = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", _css()))
    lighter, darker = sorted((_luminance(colors[text]), _luminance(colors[background])))[::-1]
    assert (lighter + 0.05) / (darker + 0.05) >= minimum
