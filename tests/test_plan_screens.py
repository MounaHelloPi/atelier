import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from atelier.cutting import cutting_cards, record_cut
from atelier.db import create_all
from atelier.i18n import translate
from atelier.llm.providers import default_model
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    CardKind,
    Event,
    Operation,
    Plan,
    PlanningRules,
    PlanSource,
    PlanStatus,
    PunchKind,
    Worker,
)
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning import service
from atelier.planning.columns import Column
from atelier.planning.planner import WORKDAY_MINUTES, build_plan, card_minutes
from atelier.planning.rules import parse_rules
from atelier.planning.schemas import PlannedCard, PlanProposal, Snapshot
from atelier.planning.service import build_snapshot, replay_decision, set_skills
from atelier.punching import create_worker, punch
from atelier.shop import FakeShop
from atelier.web_forms import duration_text
from tests.database import database_url
from tests.fake_anthropic import FakeClient, Response
from tests.owner import login_owner

FORM = {"content-type": "application/x-www-form-urlencoded"}
T0 = datetime(2027, 1, 4, 8, 0)


class Script:
    """Réponses du faux agent, une liste par clic sur « Demander un plan »."""

    def __init__(self) -> None:
        self.next: list[Response | Exception] = []
        self.clients: list[FakeClient] = []

    def __call__(self) -> FakeClient:
        client = FakeClient(*self.next)
        self.clients.append(client)
        return client


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def client(script: Script) -> Iterator[TestClient]:
    app = create_app(
        database_url=database_url(),
        clock=lambda: T0 + timedelta(hours=2),
        agent_client=script,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        asm, fin = Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")
        article = Article(name="Hoodie")
        s.add_all([asm, fin, article])
        s.flush()
        save_tech_sheet(
            s,
            article,
            instructions="",
            steps=[
                StepInput(operation_id=asm.id, estimated_seconds_per_piece=60),
                StepInput(operation_id=fin.id, estimated_seconds_per_piece=30),
            ],
            actor="owner",
        )
        order = create_order(
            s, FakeShop({"H-S": "active"}), article, {"H-S": 10}, date(2027, 1, 10), actor="owner"
        )
        launch_order(s, order, actor="owner")
        create_worker(s, "A1", "Prénomun", actor="owner")
        create_worker(s, "B2", "Prénomdeux", actor="owner")
        workers = {w.code: w for w in s.query(Worker)}
        set_skills(s, workers["A1"], {asm.id, fin.id}, can_cut=False, actor="owner")
        set_skills(s, workers["B2"], {fin.id}, can_cut=True, actor="owner")
        punch(s, "B2", PunchKind.ARRIVAL, at=T0)
        cut = cutting_cards(s, order)[0]
        punch(s, "B2", PunchKind.CARD_START, at=T0, card_id=cut.id)
        punch(s, "B2", PunchKind.CARD_END, at=T0 + timedelta(minutes=30), card_id=cut.id)
        record_cut(s, cut, 10, default_batch_size=10, actor="owner")
        punch(s, "A1", PunchKind.ARRIVAL, at=T0 + timedelta(minutes=40))
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _cards(client: TestClient) -> dict[str, int]:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        batches = s.query(Card).filter_by(kind=CardKind.BATCH).all()
        return {b.operation.code: b.id for b in batches if b.operation}


def _post(client: TestClient, url: str, body: str = "") -> object:
    return client.post(url, content=body, headers=FORM)


def test_plan_page_shows_rules_and_no_plan(client: TestClient) -> None:
    page = client.get("/plan").text
    assert escape(translate("fr", "plan.none")) in page
    assert "Commande urgente d" in page


def test_proposal_then_validation(client: TestClient) -> None:
    response = _post(client, "/plan/proposer")
    assert response.status_code == 303  # type: ignore[attr-defined]
    assert response.headers["location"] == "/plan"  # type: ignore[attr-defined]
    page = client.get("/plan").text
    assert escape(translate("fr", "home.hero.validate")) in page
    assert "Prénomdeux" in page and "Finition" in page and "Hoodie" in page
    assert escape(translate("fr", "plan.card.new")) not in page  # aucun plan suivi à comparer
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan_id = s.query(Plan).one().id
    assert _post(client, f"/plan/{plan_id}/valider").status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Plan, plan_id).status is PlanStatus.VALIDATED  # type: ignore[union-attr]
    # Un plan est suivi : le bouton devient « Replanifier » (tâche 2.1).
    page = client.get("/plan").text
    assert escape(translate("fr", "plan.replan")) in page
    assert escape(translate("fr", "plan.propose")) not in page


def test_refused_plan_is_not_displayed(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Le vérificateur contrôle aussi le planificateur : un plan faux n'arrive pas à l'écran."""
    cards = _cards(client)
    wrong = PlanProposal(
        assignments=[
            PlannedCard(card_id=cards["ASM"], worker_code="B2", position=0),
            PlannedCard(card_id=cards["FIN"], worker_code="B2", position=1),
        ]
    )
    monkeypatch.setattr(service, "build_plan", lambda *_args, **_kwargs: wrong)
    response = _post(client, "/plan/proposer")
    location = response.headers["location"]  # type: ignore[attr-defined]
    assert location.startswith("/plan?refus=")
    page = client.get(location)
    assert page.status_code == 422
    assert escape(translate("fr", "plan.refused")) in page.text
    expected = translate("fr", "plan.violation.skill", card=cards["ASM"], worker="Prénomdeux")
    assert escape(expected) in page.text
    assert escape(translate("fr", "home.hero.validate")) not in page.text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Plan).count() == 0


def test_owner_changes_an_assignment(client: TestClient) -> None:
    cards = _cards(client)
    _post(client, "/plan/proposer")
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan_id = s.query(Plan).one().id
    ok = _post(client, f"/plan/{plan_id}/affectation", f"card_id={cards['FIN']}&place=A1:1")
    assert ok.status_code == 303  # type: ignore[attr-defined]
    bad = _post(client, f"/plan/{plan_id}/affectation", f"card_id={cards['ASM']}&place=B2:0")
    assert bad.status_code == 422  # type: ignore[attr-defined]


def test_manual_plan_refuses_a_forgotten_card(client: TestClient) -> None:
    cards = _cards(client)
    assert client.get("/plan/manuel").status_code == 200
    body = (
        f"card_id={cards['ASM']}&worker_code=A1&position=0"
        f"&card_id={cards['FIN']}&worker_code=B2&position=0"
    )
    assert _post(client, "/plan/manuel", body).status_code == 303  # type: ignore[attr-defined]
    forgotten = (
        f"card_id={cards['ASM']}&worker_code=A1&position=0"
        f"&card_id={cards['FIN']}&worker_code=&position=0"
    )
    refused = client.post("/plan/manuel", content=forgotten, headers=FORM)
    assert refused.status_code == 422


def test_unknown_error_is_not_shown(client: TestClient) -> None:
    page = client.get("/plan?erreur=n_importe_quoi").text
    assert 'role="alert"' not in page


def test_plan_needs_neither_agent_nor_key(client: TestClient, script: Script) -> None:
    """Tâche 7.3 (ADR 0038) : décision du code, tracée et rejouable, sans créer de client."""
    cards = _cards(client)
    assert _post(client, "/plan/proposer").headers["location"] == "/plan"  # type: ignore[attr-defined]
    assert script.clients == []
    assert _pending(client)[1] == {cards["ASM"]: ("A1", 0), cards["FIN"]: ("B2", 0)}
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        event = s.query(Event).filter_by(kind="plan.decision").one()
        assert (event.actor, event.payload["source"]) == ("code", "code")
        assert s.query(Plan).one().source is PlanSource.CODE
        assert replay_decision(s, event.id) == []
        snapshot = Snapshot.model_validate(event.payload["snapshot"])
        proposal = PlanProposal.model_validate(event.payload["proposal"])
        rules = s.query(PlanningRules).filter_by(version=event.payload["rules_version"]).one()
        assert build_plan(snapshot, parse_rules(rules.text)) == proposal


def test_rules_the_code_cannot_read_stop_the_plan(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Jamais de plan avec des règles à moitié comprises : l'écran dit quoi corriger."""
    text = service.DEFAULT_RULES.replace("2. Puis échéance la plus proche.", "2. Robes d'abord.")
    monkeypatch.setattr(service, "DEFAULT_RULES", text)
    location = _post(client, "/plan/proposer").headers["location"]  # type: ignore[attr-defined]
    assert location == "/plan?erreur=rules"
    page = client.get(location).text
    assert escape(translate("fr", "plan.error.rules")) in page
    assert escape(translate("fr", "plan.rules.unknown", rule="2. Robes d'abord.")) in page
    missing = translate("fr", "plan.criterion.due_date")
    assert escape(translate("fr", "plan.rules.missing", rule=missing)) in page
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Plan).count() == 0
        assert s.query(Event).filter_by(kind="plan.decision").one().payload["error"] == "rules"


def test_client_without_any_credential_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Démo sans fichier `.env` (tâche 1.9) : le SDK crée le client sans clé puis échoue à
    l'appel. Hermétique : aucun appel au modèle n'est possible, quel que soit le poste."""
    import anthropic

    class NoCredentials:
        def __init__(self, **options: Any) -> None: ...

        api_key = None
        auth_token = None
        credentials = None

    monkeypatch.setattr(anthropic, "Anthropic", NoCredentials)
    with pytest.raises(RuntimeError):
        default_model()


def test_skills_screen(client: TestClient) -> None:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        b2 = s.query(Worker).filter_by(code="B2").one()
        asm = s.query(Operation).filter_by(code="ASM").one()
        b2_id, asm_id = b2.id, asm.id
    assert client.get(f"/ouvrieres/{b2_id}/competences").status_code == 200
    ok = _post(client, f"/ouvrieres/{b2_id}/competences", f"operation_id={asm_id}")
    assert ok.status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        b2 = s.get(Worker, b2_id)
        assert b2 is not None and b2.can_cut is False
    bad = _post(client, f"/ouvrieres/{b2_id}/competences", "operation_id=999")
    assert bad.status_code == 422  # type: ignore[attr-defined]
    assert client.get("/ouvrieres/999/competences").status_code == 404


def test_unknown_or_non_pending_plan_is_404(client: TestClient) -> None:
    assert _post(client, "/plan/42/valider").status_code == 404  # type: ignore[attr-defined]


def test_plan_no_longer_valid_is_withdrawn_at_validation(client: TestClient) -> None:
    _post(client, "/plan/proposer")
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan_id = s.query(Plan).one().id
        punch(s, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
        s.commit()
    response = _post(client, f"/plan/{plan_id}/valider")
    assert response.status_code == 422  # type: ignore[attr-defined]
    text = response.text  # type: ignore[attr-defined]
    assert escape(translate("fr", "plan.refused")) in text
    assert escape(translate("fr", "home.hero.validate")) not in text
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Plan, plan_id).status is PlanStatus.REJECTED  # type: ignore[union-attr]


def test_manual_plan_auto_ranks_and_justified_blank(client: TestClient) -> None:
    cards = _cards(client)
    body = (
        f"card_id={cards['ASM']}&worker_code=A1&position="
        f"&card_id={cards['FIN']}&worker_code=A1&position="
    )
    assert _post(client, "/plan/manuel", body).status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one()
        assert sorted(a.position for a in plan.assignments) == [0, 1]
    unreadable = client.post(
        "/plan/manuel", content=f"card_id={cards['ASM']}&worker_code=A1&position=x", headers=FORM
    )
    assert unreadable.status_code == 422
    assert escape(translate("fr", "plan.error.unreadable")) in unreadable.text


def test_manual_plan_blank_rank_goes_after_the_typed_ones(client: TestClient) -> None:
    """Rang vide placé avant une ligne au rang tapé : il passe après la dernière carte de
    l'ouvrière, au lieu de prendre le même rang (docs/A-FAIRE.md, 8 octies)."""
    cards = _cards(client)
    body = (
        f"card_id={cards['FIN']}&worker_code=A1&position="
        f"&card_id={cards['ASM']}&worker_code=A1&position=0"
    )
    assert _post(client, "/plan/manuel", body).status_code == 303  # type: ignore[attr-defined]
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one()
        ranks = {a.card_id: a.position for a in plan.assignments}
    assert ranks == {cards["ASM"]: 0, cards["FIN"]: 1}


def _row(page: str, card_id: int) -> str:
    start = page.index(f'name="card_id" value="{card_id}"')
    return page[start : page.index("</tr>", start)]


def test_refused_manual_plan_keeps_what_was_typed(client: TestClient) -> None:
    """Recette du 13 décembre 2026 : un refus effaçait toute la saisie."""
    cards = _cards(client)
    body = (
        f"card_id={cards['ASM']}&worker_code=A1&position=3"
        f"&card_id={cards['FIN']}&worker_code=&position="
    )
    refused = _post(client, "/plan/manuel", body)
    assert refused.status_code == 422  # type: ignore[attr-defined]
    row = _row(refused.text, cards["ASM"])  # type: ignore[attr-defined]
    assert '<option value="A1" selected>' in row and 'value="3"' in row


def test_forgotten_card_says_who_can_do_it(client: TestClient) -> None:
    cards = _cards(client)
    body = (
        f"card_id={cards['ASM']}&worker_code=A1&position="
        f"&card_id={cards['FIN']}&worker_code=&position="
    )
    page = _post(client, "/plan/manuel", body).text  # type: ignore[attr-defined]
    who = "Prénomun, Prénomdeux"
    message = translate("fr", "plan.violation.forgotten_manual", card=cards["FIN"], who=who)
    assert escape(message) in page


def test_manual_lines_say_what_the_card_is(client: TestClient) -> None:
    cards = _cards(client)
    row = _row(client.get("/plan/manuel").text, cards["FIN"])
    assert "Finition" in row and "Hoodie" in row
    assert escape(translate("fr", "plan.manual_card", order=1, batch=1, sku="H-S")) in row


def test_manual_plan_offers_only_who_can_do_the_card(client: TestClient) -> None:
    cards = _cards(client)
    page = client.get("/plan/manuel").text
    assert 'value="B2"' not in _row(page, cards["ASM"])  # B2 ne sait pas assembler
    assert 'value="A1"' in _row(page, cards["ASM"]) and 'value="B2"' in _row(page, cards["FIN"])


# Colonnes (tâche 3.9) ------------------------------------------------------------------------
def _propose(client: TestClient, *assignments: tuple[int, str, int]) -> str:
    """Plan précis, posé par l'écran du plan à la main."""
    lines = [f"card_id={c}&worker_code={w}&position={p}" for c, w, p in assignments]
    assert _post(client, "/plan/manuel", "&".join(lines)).status_code == 303  # type: ignore[attr-defined]
    return client.get("/plan").text


def _pending(client: TestClient) -> tuple[int, dict[int, tuple[str, int]]]:
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        plan = s.query(Plan).filter_by(status=PlanStatus.PROPOSED).one()
        return plan.id, {a.card_id: (a.worker.code, a.position) for a in plan.assignments}


def _column(page: str, code: str) -> str:
    """Colonne d'une ouvrière dans le plan proposé ; « personne » : sans ouvrière."""
    found = re.search(rf'<section [^>]*data-drop="{code}".*?</section>', page, re.S)
    assert found
    return found[0]


def test_one_column_per_worker_in_queue_order(client: TestClient) -> None:
    cards = _cards(client)
    page = _propose(client, (cards["FIN"], "A1", 1), (cards["ASM"], "A1", 0))
    column = _column(page, "A1")
    assert "Prénomun" in column and "H-S" in column
    assert column.index("Assemblage") < column.index("Finition")


def test_card_is_moved_from_its_own_menu(client: TestClient) -> None:
    cards = _cards(client)
    page = _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    plan_id, _ = _pending(client)
    assert f'href="/plan?carte={cards["FIN"]}#carte-{cards["FIN"]}"' in _column(page, "B2")
    chosen = client.get(f"/plan?carte={cards['ASM']}").text
    assert 'name="vers" value="A1"' not in chosen  # déjà à elle
    assert 'name="vers" value="B2"' not in chosen  # B2 ne sait pas assembler
    assert 'name="vers" value="personne"' in chosen
    assert 'name="vers" value="A1"' in client.get(f"/plan?carte={cards['FIN']}").text
    moved = client.post(
        f"/plan/{plan_id}/affectation",
        content=f"card_id={cards['FIN']}&vers=A1",
        headers=FORM,
    )
    assert moved.headers["location"] == f"/plan#carte-{cards['FIN']}"
    assert f'id="carte-{cards["FIN"]}"' in client.get("/plan").text
    assert _pending(client)[1] == {cards["ASM"]: ("A1", 0), cards["FIN"]: ("A1", 1)}


def test_moving_first_shifts_the_queue_and_is_still_checked(client: TestClient) -> None:
    """La place demandée est libérée ; ici l'ordre des opérations est violé : rien ne change."""
    cards = _cards(client)
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    plan_id, before = _pending(client)
    refused = client.post(
        f"/plan/{plan_id}/affectation",
        content=f"card_id={cards['FIN']}&place=A1:0",
        headers=FORM,
    )
    assert refused.status_code == 422
    expected = translate("fr", "plan.violation.operation_order", card=cards["FIN"])
    assert escape(expected) in refused.text
    assert escape(translate("fr", "plan.change_refused")) in refused.text
    assert escape(translate("fr", "plan.refused")) not in refused.text
    position = translate("fr", "plan.violation.position", worker="A1")
    assert escape(position) not in refused.text
    assert _pending(client)[1] == before


@pytest.mark.parametrize("place", ["", "A1", "A1:", ":0", "A1:-1", "A1:x"])
def test_unreadable_place_is_refused(client: TestClient, place: str) -> None:
    cards = _cards(client)
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    plan_id, before = _pending(client)
    body = f"card_id={cards['FIN']}&place={place}"
    response = client.post(f"/plan/{plan_id}/affectation", content=body, headers=FORM)
    assert response.status_code == 422
    assert _pending(client)[1] == before


def test_changes_are_marked_on_the_cards(client: TestClient) -> None:
    cards = _cards(client)
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    _post(client, f"/plan/{_pending(client)[0]}/valider")
    same = _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    assert escape(translate("fr", "plan.no_change")) in same and "job changed" not in same
    other = _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "A1", 1))
    assert other.count("job changed") == 1
    assert escape(translate("fr", "plan.card.moved", worker="Prénomdeux")) in other
    assert escape(translate("fr", "plan.changes")) in other


def test_nothing_is_offered_before_a_card_in_progress(client: TestClient) -> None:
    cards = _cards(client)
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        punch(s, "A1", PunchKind.CARD_START, at=T0 + timedelta(hours=1), card_id=cards["ASM"])
        s.commit()
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "A1", 1))
    page = client.get(f"/plan?carte={cards['FIN']}").text
    assert 'name="place"' not in page  # ni plus tôt, ni plus tard
    assert f"?carte={cards['ASM']}" not in page  # le travail en cours ne se donne pas
    # Déposée tout en haut, la carte se range derrière le travail en cours.
    client.post(
        f"/plan/{_pending(client)[0]}/affectation",
        content=f"card_id={cards['FIN']}&vers=A1&rang=0",
        headers=FORM,
    )
    assert _pending(client)[1] == {cards["ASM"]: ("A1", 0), cards["FIN"]: ("A1", 1)}


def test_absent_worker_is_never_offered(client: TestClient) -> None:
    cards = _cards(client)
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        punch(s, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
        s.commit()
    assert 'value="A1:' not in client.get("/plan").text


def test_columns_show_nothing_to_compare_workers() -> None:
    """Liste blanche : seul le temps estimé, le même pour toutes, se montre (ADR 0061). Un temps
    réel, un retard ou une note par ouvrière casse ce test (ADR 0024)."""
    from dataclasses import fields

    from atelier.planning.columns import Column, PlanCard

    # `idle` : « Sans tâche », demandé par la propriétaire (ADR 0056) ; un état, pas une mesure.
    assert {f.name for f in fields(Column)} == {
        "code",
        "worker",
        "cards",
        "reordered",
        "idle",
        "machines",
        "minutes",
    }
    assert {f.name for f in fields(PlanCard)} == {
        "id",
        "article",
        "order",
        "operation",
        "batch",
        "rework",
        "sku",
        "quantity",
        "minutes",
        "urgent",
        "in_progress",
        "done",
        "moved_from",
        "is_new",
        "reason",
        "can",
        "then",
    }


def test_plan_shows_the_planned_time_and_says_when_it_is_too_long(client: TestClient) -> None:
    cards = _cards(client)
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "A1", 1))
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        views = {c.id: c for c in build_snapshot(s, T0, min_batches=5).cards}
    total = sum(card_minutes(views[cards[k]]) for k in ("ASM", "FIN"))
    column = _column(client.get("/plan").text, "A1")
    assert f"Prévu : {duration_text(total)}" in column
    assert f"Environ {duration_text(card_minutes(views[cards['ASM']]))}" in column
    over = {
        m: Column("A1", "A1", [], False, minutes=m).over_a_day
        for m in (WORKDAY_MINUTES, WORKDAY_MINUTES + 1)
    }
    assert WORKDAY_MINUTES == 450 and list(over.values()) == [False, True]
    assert "Prévu" not in client.get("/grand-ecran").text


@pytest.mark.parametrize(("minutes", "text"), [(45, "45 min"), (120, "2 h"), (450, "7 h 30")])
def test_duration_reads_like_a_clock(minutes: int, text: str) -> None:
    assert duration_text(minutes) == text


def test_lot_goes_back_without_a_worker_then_is_shared_out(client: TestClient) -> None:
    """Tâche 8.5 : un lot remis « Sans ouvrière » emmène sa suite ; le plan se valide quand même ;
    « Tout répartir » redonne ce qui reste."""
    cards = _cards(client)
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    plan_id, before = _pending(client)
    body = f"card_id={cards['ASM']}&vers=personne"
    client.post(f"/plan/{plan_id}/affectation", content=body, headers=FORM)
    assert _pending(client)[1] == {}
    waiting = _column(client.get("/plan").text, "personne")
    assert "Assemblage" in waiting and f'id="carte-{cards["FIN"]}"' not in waiting
    assert escape(translate("fr", "plan.card.then", operations="Finition")) in waiting
    _post(client, f"/plan/{plan_id}/repartir")
    assert _pending(client)[1].keys() == before.keys()
    client.post(f"/plan/{plan_id}/affectation", content=body, headers=FORM)
    _post(client, f"/plan/{plan_id}/valider")
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Plan, plan_id).status is PlanStatus.VALIDATED  # type: ignore[union-attr]


def test_validated_plan_is_changed_through_a_copy(client: TestClient) -> None:
    """« Changer le plan » : le plan validé reste suivi tant que la copie n'est pas validée."""
    cards = _cards(client)
    assert _post(client, "/plan/changer").status_code == 404  # type: ignore[attr-defined]
    _propose(client, (cards["ASM"], "A1", 0), (cards["FIN"], "B2", 0))
    first, before = _pending(client)
    _post(client, f"/plan/{first}/valider")
    _post(client, "/plan/changer")
    copy, content = _pending(client)
    assert copy != first and content == before
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Plan, first).status is PlanStatus.VALIDATED  # type: ignore[union-attr]
