"""Grand écran (tâche 1.7) : prénom, lot en cours, lot suivant ; ni motif, ni retard, ni note."""

import dataclasses
import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.board import BoardCard, BoardRow, build_board
from atelier.db import create_all
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Assignment,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    Plan,
    PlanStatus,
    ProductionOrder,
    PunchKind,
    Variant,
    Worker,
)
from atelier.punching import create_worker, punch
from tests.owner import define_owner_password, login_owner

T0 = datetime(2027, 1, 4, 8, 0)  # UTC
NOW = T0 + timedelta(hours=2)


def _workshop(s: Session) -> dict[str, int]:
    """Deux ouvrières présentes, une absente ; un ordre en retard ; un plan validé
    avec une alerte de retard et une carte laissée de côté avec un motif."""
    asm = Operation(code="ASM", name="Assemblage")
    fin = Operation(code="FIN", name="Finition")
    article = Article(name="Hoodie")
    variant = Variant(article=article, sku="HOOD-BLEU-M")
    order = ProductionOrder(
        article=article,
        due_date=date(2026, 12, 20),  # échéance passée : l'ordre est en retard
        urgent=True,
        status=OrderStatus.IN_PRODUCTION,
        instructions="Consigne de l'ordre",
    )
    order.lines.append(OrderLine(variant=variant, quantity=30))
    s.add_all([asm, fin])
    s.flush()
    order.steps = [
        OrderStep(position=i, operation_id=op.id, estimated_seconds_per_piece=60)
        for i, op in enumerate([asm, fin])
    ]
    s.add(order)
    s.flush()

    def batch(op: Operation, number: int) -> Card:
        c = Card(
            order=order,
            kind=CardKind.BATCH,
            operation=op,
            variant=variant,
            batch_number=number,
            quantity=10,
        )
        s.add(c)
        return c

    a1, a2, a3 = batch(asm, 1), batch(asm, 2), batch(asm, 3)
    f1, f2 = batch(fin, 1), batch(fin, 2)
    s.flush()

    create_worker(s, "ZK7Q", "Prénomun", actor="owner")
    create_worker(s, "WX4R", "Prénomdeux", actor="owner")
    create_worker(s, "YV9T", "Prénomtrois", actor="owner")  # absente
    w = {x.code: x for x in s.query(Worker)}

    plan = Plan(
        status=PlanStatus.VALIDATED,
        alerts=["Échéance menacée : retard de 3 jours sur l'ordre"],
        unassigned=[{"card_id": f2.id, "reason": "motif : absente aujourd'hui"}],
        assignments=[
            Assignment(card_id=a1.id, worker_id=w["ZK7Q"].id, position=0),
            Assignment(card_id=a2.id, worker_id=w["ZK7Q"].id, position=1),
            Assignment(card_id=a3.id, worker_id=w["ZK7Q"].id, position=2),
            Assignment(card_id=f1.id, worker_id=w["YV9T"].id, position=0),
        ],
    )
    s.add(plan)
    s.add(
        Event(
            kind="punch.corrected",
            entity="punch",
            entity_id=0,
            actor="owner",
            payload={"motif": "oubli de pointage", "note": 12},
        )
    )
    s.flush()

    punch(s, "ZK7Q", PunchKind.ARRIVAL, at=T0)
    punch(s, "WX4R", PunchKind.ARRIVAL, at=T0)
    # ZK7Q a fini le lot 1 et commencé le lot 2 : le suivant est le lot 3.
    punch(s, "ZK7Q", PunchKind.CARD_START, at=T0, card_id=a1.id)
    punch(s, "ZK7Q", PunchKind.CARD_END, at=T0 + timedelta(minutes=30), card_id=a1.id)
    punch(s, "ZK7Q", PunchKind.CARD_START, at=T0 + timedelta(minutes=31), card_id=a2.id)
    return {"a1": a1.id, "a2": a2.id, "a3": a3.id, "f1": f1.id, "f2": f2.id}


def _row(board: list[BoardRow], first_name: str) -> BoardRow:
    return next(r for r in board if r.first_name == first_name)


# Service -------------------------------------------------------------------------
def test_board_lists_present_workers_only(session: Session) -> None:
    _workshop(session)
    names = [r.first_name for r in build_board(session, NOW)]
    assert names == ["Prénomdeux", "Prénomun"]  # absente non affichée ; tri par prénom


def test_current_and_next_batch_come_from_punches_and_validated_plan(session: Session) -> None:
    ids = _workshop(session)
    row = _row(build_board(session, NOW), "Prénomun")
    assert row.current == BoardCard(
        card_id=ids["a2"],
        operation="Assemblage",
        article="Hoodie",
        sku="HOOD-BLEU-M",
        quantity=10,
    )
    assert row.next is not None and row.next.card_id == ids["a3"]  # lot 1 terminé, sauté
    idle = _row(build_board(session, NOW), "Prénomdeux")
    assert idle.current is None and idle.next is None


def test_next_batch_skips_cards_started_by_someone_else(session: Session) -> None:
    ids = _workshop(session)
    # WX4R commence le lot 3, prévu pour ZK7Q : ce n'est plus le suivant de ZK7Q.
    punch(session, "WX4R", PunchKind.CARD_START, at=NOW, card_id=ids["a3"])
    board = build_board(session, NOW)
    assert _row(board, "Prénomun").next is None
    current = _row(board, "Prénomdeux").current
    assert current is not None and current.card_id == ids["a3"]


def test_paused_batch_of_the_worker_is_her_next(session: Session) -> None:
    ids = _workshop(session)
    # Départ puis retour le lendemain : le lot 2 est en pause et reste à ZK7Q (ADR 0019).
    punch(session, "ZK7Q", PunchKind.DEPARTURE, at=T0 + timedelta(hours=8))
    tomorrow = T0 + timedelta(days=1)
    punch(session, "ZK7Q", PunchKind.ARRIVAL, at=tomorrow)
    row = _row(build_board(session, tomorrow), "Prénomun")
    assert row.current is None
    assert row.next is not None and row.next.card_id == ids["a2"]
    assert session.get(Card, ids["a2"]).status is CardStatus.PAUSED  # type: ignore[union-attr]


def test_paused_batch_reassigned_by_the_validated_plan_is_next_for_the_new_worker(
    session: Session,
) -> None:
    ids = _workshop(session)
    # ZK7Q part avec le lot 2 en pause et ne revient pas ; le plan validé le donne à WX4R.
    punch(session, "ZK7Q", PunchKind.DEPARTURE, at=T0 + timedelta(hours=8))
    session.query(Plan).one().status = PlanStatus.SUPERSEDED
    wx4r = session.query(Worker).filter_by(code="WX4R").one()
    session.add(
        Plan(
            status=PlanStatus.VALIDATED,
            assignments=[Assignment(card_id=ids["a2"], worker_id=wx4r.id, position=0)],
        )
    )
    session.flush()
    tomorrow = T0 + timedelta(days=1)
    punch(session, "WX4R", PunchKind.ARRIVAL, at=tomorrow)
    row = _row(build_board(session, tomorrow), "Prénomdeux")
    assert row.next is not None and row.next.card_id == ids["a2"]


def test_board_shows_nothing_about_an_exit(session: Session) -> None:
    ids = _workshop(session)
    before = _row(build_board(session, NOW), "Prénomun")
    punch(session, "ZK7Q", PunchKind.EXIT, at=NOW)
    row = _row(build_board(session, NOW + timedelta(minutes=5)), "Prénomun")
    # Toujours affichée ; son lot en pause redevient son lot suivant ; aucune mention de sortie.
    assert row.current is None
    assert row.next is not None and row.next.card_id == ids["a2"]
    assert before.current is not None and before.current.card_id == ids["a2"]


def test_no_validated_plan_means_no_next_batch(session: Session) -> None:
    _workshop(session)
    session.query(Plan).one().status = PlanStatus.PROPOSED  # proposé, pas encore validé
    session.flush()
    assert all(r.next is None for r in build_board(session, NOW))


def test_cutting_card_has_no_operation(session: Session) -> None:
    ids = _workshop(session)
    order = session.get(Card, ids["a1"]).order  # type: ignore[union-attr]
    cut = Card(order=order, kind=CardKind.CUTTING, variant=order.lines[0].variant, quantity=30)
    session.add(cut)
    session.flush()
    punch(session, "WX4R", PunchKind.CARD_START, at=NOW, card_id=cut.id)
    current = _row(build_board(session, NOW), "Prénomdeux").current
    assert current is not None and current.operation is None


def test_board_carries_only_name_and_batches() -> None:
    """Garde-fou : ajouter un champ (échéance, retard, motif, note, code…) casse ce test."""
    assert [f.name for f in dataclasses.fields(BoardRow)] == ["first_name", "current", "next"]
    assert [f.name for f in dataclasses.fields(BoardCard)] == [
        "card_id",
        "operation",
        "article",
        "sku",
        "quantity",
    ]


# Écran ----------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url="sqlite://", clock=lambda: NOW)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        app.state.ids = _workshop(s)
        s.commit()
    with TestClient(app) as c:
        define_owner_password(app)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _visible_text(html: str) -> str:
    """Texte du contenu (`<main>`), sans l'en-tête, dont le bouton « Retour à l'accueil »."""
    main = html.split("<main>", 1)[1].split("</main>", 1)[0]
    return re.sub(r"<[^>]*>", " ", main)


def test_board_screen_shows_name_current_and_next(client: TestClient) -> None:
    ids = client.app_state.ids  # type: ignore[attr-defined]
    response = client.get("/grand-ecran")
    assert response.status_code == 200
    page = response.text
    assert escape(translate("fr", "board.title")) in page
    assert "Prénomun" in page and "Prénomdeux" in page
    assert "Prénomtrois" not in page
    for card in (ids["a2"], ids["a3"]):
        number = escape(translate("fr", "board.card_number", card=card))
        assert f'<span class="card-no">{number}</span>' in page
    work = escape(translate("fr", "board.card_work", operation="Assemblage", quantity=10))
    assert page.count(f'<span class="card-work">{work}</span>') == 2
    # Le SKU a sa propre ligne, qui ne se coupe pas au trait d'union (feuille de style).
    assert page.count('<span class="sku">HOOD-BLEU-M</span>') == 2
    # Le nom de l'article parle plus que la référence (recette du 13 décembre 2026).
    assert page.count('<span class="article">Hoodie</span>') == 2
    assert page.count('<table class="board">') == 1
    assert 'http-equiv="refresh"' in page


def test_board_screen_splits_in_two_columns_beyond_six(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un écran mural ne se fait pas défiler : au-delà de six ouvrières présentes, deux
    colonnes (recette du 13 décembre 2026 : trois ouvrières visibles sur six)."""
    import atelier.web_board

    card = BoardCard(card_id=1, operation="Assemblage", article="Hoodie", sku="H-M", quantity=10)
    rows = [BoardRow(first_name=f"Prénom{i}", current=card, next=None) for i in range(7)]
    monkeypatch.setattr(atelier.web_board, "build_board", lambda session, at: rows)
    page = client.get("/grand-ecran").text
    assert page.count('<table class="board">') == 2
    assert 'class="board-columns"' in page
    assert all(f"Prénom{i}" in page for i in range(7))
    assert page.index("Prénom3") < page.index("Prénom4")  # colonne de gauche remplie d'abord


def test_board_screen_shows_no_reason_delay_or_score(client: TestClient) -> None:
    """Critère de la tâche 1.7 : ni motif, ni retard, ni note ; ni échéance, ni urgence,
    ni alerte, ni consigne, ni code d'ouvrière (le code sert à pointer)."""
    text = _visible_text(client.get("/grand-ecran").text).lower()
    for word in ("motif", "retard", "note", "échéance", "urgent", "alerte", "consigne"):
        assert word not in text, word
    for leaked in ("2026-12-20", "20/12", "absente aujourd'hui", "oubli de pointage"):
        assert leaked not in text, leaked
    for code in ("zk7q", "wx4r", "yv9t"):
        assert code not in text, code


def test_board_screen_shows_no_exit(client: TestClient) -> None:
    """Critère de la tâche 2.2 : une ouvrière sortie reste affichée, sans mention de sortie."""
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        punch(s, "ZK7Q", PunchKind.EXIT, at=NOW - timedelta(minutes=45))
        s.commit()
    text = _visible_text(client.get("/grand-ecran").text).lower()
    assert "prénomun" in text
    for word in ("sortie", "sortie depuis", "retour", "absente", "pause"):
        assert word not in text, word


def test_board_screen_without_anyone_present() -> None:
    app = create_app(database_url="sqlite://", clock=lambda: NOW)
    create_all(app.state.engine)
    with TestClient(app) as c:
        define_owner_password(app)
        page = c.get("/grand-ecran").text
    assert escape(translate("fr", "board.empty")) in page


def test_more_links_to_board(client: TestClient) -> None:
    assert 'href="/grand-ecran"' in login_owner(client).get("/plus").text
