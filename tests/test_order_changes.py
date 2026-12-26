"""Suspendre, corriger, annuler une commande (ADR 0067)."""

from collections.abc import Iterator, Mapping
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, open_blockage, open_blockages
from atelier.board import build_board, next_card, without_task
from atelier.chat.agent import CHANGE_SCHEMAS
from atelier.cutting import CuttingRefusedError, cutting_cards, record_cut
from atelier.db import create_all
from atelier.i18n import translate
from atelier.lots import orders_with_lots
from atelier.main import create_app
from atelier.models import (
    Article,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderStatus,
    ProductionOrder,
    PunchKind,
    Worker,
)
from atelier.order_changes import (
    OrderChangeError,
    cancel_effects,
    cancel_order,
    correct_order,
    resume_order,
    suspend_order,
)
from atelier.orders import (
    FrozenOrderError,
    StepInput,
    create_order,
    launch_order,
    save_tech_sheet,
)
from atelier.planning.schemas import PlannedCard, PlanProposal, UnassignedCard
from atelier.planning.service import (
    build_snapshot,
    current_plan,
    manual_plan,
    pending_plan,
    set_skills,
    validate_plan,
)
from atelier.punch_view import build_punch_view
from atelier.punching import PunchRefusedError, create_worker, current_card, punch
from atelier.shipments import kept_pieces, send_shipment, validate_shipment
from atelier.shop import FakeShop
from tests.database import database_url
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)
DUE = date(2027, 1, 10)
SHOP = FakeShop({"H-BLEU-S": "active", "H-BLEU-M": "active"})
FORM = {"content-type": "application/x-www-form-urlencoded"}


def _at(minute: int) -> datetime:
    return T0 + timedelta(minutes=minute)


@pytest.fixture
def order(session: Session) -> ProductionOrder:
    """Deux tailles lancées ; Amel est là, sait couper et assembler."""
    return _launched(session)


def _launched(session: Session) -> ProductionOrder:
    asm, fin = Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")
    article = Article(name="Hoodie")
    session.add_all([asm, fin, article])
    session.flush()
    steps = [StepInput(operation_id=o.id, estimated_seconds_per_piece=60) for o in (asm, fin)]
    save_tech_sheet(session, article, instructions="Doubler", steps=steps, actor="owner")
    amel = create_worker(session, "A1", "Amel", actor="owner")
    set_skills(session, amel, {asm.id, fin.id}, can_cut=True, actor="owner")
    quantities = {"H-BLEU-S": 20, "H-BLEU-M": 10}
    order = create_order(session, SHOP, article, quantities, DUE, actor="owner")
    launch_order(session, order, actor="owner")
    punch(session, "A1", PunchKind.ARRIVAL, at=T0)
    return order


def _work(session: Session, card: Card, start: int, end: int | None = None) -> None:
    punch(session, "A1", PunchKind.CARD_START, at=_at(start), card_id=card.id)
    if end is not None:
        punch(session, "A1", PunchKind.CARD_END, at=_at(end), card_id=card.id)


def _cut_all(session: Session, order: ProductionOrder) -> list[Card]:
    """Tout est coupé, un lot par taille ; rend les cartes des lots, dans l'ordre du travail."""
    for i, cut in enumerate(cutting_cards(session, order)):
        _work(session, cut, 10 * i + 1, 10 * i + 5)
        record_cut(session, cut, cut.quantity, default_batch_size=50, actor="owner")
    return session.query(Card).filter_by(kind=CardKind.BATCH).order_by(Card.id).all()


def _follow(session: Session, minute: int, *, validate: bool = True) -> None:
    """Amel reçoit tout ce qui reste à faire."""
    at = _at(minute)
    cards = build_snapshot(session, at, min_batches=5).cards
    proposal = PlanProposal(
        assignments=[
            PlannedCard(card_id=c.id, worker_code="A1", position=i) for i, c in enumerate(cards)
        ],
        unassigned=[],
        alerts=[],
    )
    plan = manual_plan(session, proposal, at=at, min_batches=5, actor="owner")
    if validate:
        validate_plan(session, plan, at=at, min_batches=5, actor="owner")


def _correct(
    session: Session,
    order: ProductionOrder,
    quantities: Mapping[str, int],
    *,
    due: date | None = None,
    minute: int = 60,
) -> None:
    correct_order(
        session,
        SHOP,
        order,
        due_date=due or order.due_date,
        instructions=order.instructions,
        quantities=quantities,
        at=_at(minute),
        min_batches=5,
        actor="owner",
    )


def _cancel(session: Session, order: ProductionOrder, minute: int = 60) -> None:
    cancel_order(session, order, at=_at(minute), min_batches=5, actor="owner")


def _amel(session: Session) -> Worker:
    return session.query(Worker).filter_by(code="A1").one()


def _quantities(order: ProductionOrder) -> dict[str, int]:
    return {line.variant.sku: line.quantity for line in order.lines}


# Suspendre ---------------------------------------------------------------------------
def test_suspended_order_lets_the_running_work_end_and_starts_nothing(
    session: Session, order: ProductionOrder
) -> None:
    first, second = cutting_cards(session, order)
    _follow(session, 1)
    _work(session, first, 2)
    suspend_order(session, order, at=_at(3), actor="owner")

    (row,) = build_board(session, _at(4))
    assert row.current is not None and row.current.card_id == first.id
    assert row.next is None
    punch(session, "A1", PunchKind.CARD_END, at=_at(10), card_id=first.id)
    with pytest.raises(PunchRefusedError, match="order_suspended"):
        punch(session, "A1", PunchKind.CARD_START, at=_at(11), card_id=second.id)
    view = build_punch_view(session, _amel(session), _at(11))
    assert view.card is None and view.others == ()
    assert [w.code for w in without_task(session, _at(11))] == ["A1"]
    (work,) = orders_with_lots(session)
    assert work.suspended and {lot.cause for lot in work.lots if lot.card_id} == {
        BlockageCause.SUSPENDED
    }


def test_resumed_order_gives_back_the_followed_plan(
    session: Session, order: ProductionOrder
) -> None:
    _follow(session, 1)
    suspend_order(session, order, at=_at(2), actor="owner")
    suspend_order(session, order, at=_at(3), actor="owner")  # second clic
    resume_order(session, order, actor="owner")
    following = next_card(session, _amel(session), _at(4))
    assert following is not None and following.id == cutting_cards(session, order)[0].id
    kinds = [k for (k,) in session.query(Event.kind).filter(Event.kind.like("order.%"))]
    assert (kinds.count("order.suspended"), kinds.count("order.resumed")) == (1, 1)


def test_new_plan_leaves_a_suspended_order_aside(session: Session, order: ProductionOrder) -> None:
    suspend_order(session, order, at=_at(1), actor="owner")
    snapshot = build_snapshot(session, _at(2), min_batches=5)
    assert {c.blocked for c in snapshot.cards} == {"suspended"}
    waiting = [UnassignedCard(card_id=c.id, reason="") for c in snapshot.cards]
    proposal = PlanProposal(assignments=[], unassigned=waiting, alerts=[])
    manual_plan(session, proposal, at=_at(2), min_batches=5, actor="owner")


def test_suspension_is_not_a_declared_blockage(session: Session, order: ProductionOrder) -> None:
    """Ni la propriétaire ni l'agent ne posent cette cause sur une carte."""
    (card, _) = cutting_cards(session, order)
    with pytest.raises(BlockageError):
        open_blockage(session, BlockageCause.SUSPENDED, at=T0, actor="owner", card_id=card.id)


def test_draft_or_closed_order_is_not_suspended(session: Session, order: ProductionOrder) -> None:
    draft = create_order(session, SHOP, order.article, {"H-BLEU-S": 5}, DUE, actor="owner")
    with pytest.raises(OrderChangeError, match="draft"):
        suspend_order(session, draft, at=T0, actor="owner")
    _cancel(session, order)
    with pytest.raises(OrderChangeError, match="closed"):
        suspend_order(session, order, at=T0, actor="owner")


def test_the_agent_schema_does_not_offer_the_suspension() -> None:
    assert "suspended" not in str(CHANGE_SCHEMAS)


# Corriger ----------------------------------------------------------------------------
def test_correct_before_the_cut(session: Session, order: ProductionOrder) -> None:
    small, medium = cutting_cards(session, order)
    _follow(session, 1)
    open_blockage(session, BlockageCause.MATERIAL, at=_at(1), actor="owner", card_id=medium.id)
    due = date(2027, 1, 12)
    _correct(session, order, {"H-BLEU-S": 25, "H-BLEU-M": 0, "H-BLEU-L": 7}, due=due)

    assert _quantities(order) == {"H-BLEU-S": 25, "H-BLEU-L": 7} and order.due_date == due
    cards = cutting_cards(session, order)
    assert [(c.variant.sku if c.variant else "", c.quantity) for c in cards] == [
        ("H-BLEU-S", 25),
        ("H-BLEU-L", 7),
    ]
    plan = current_plan(session)
    assert plan is not None and [a.card_id for a in plan.assignments] == [small.id]
    assert open_blockages(session) == []
    with pytest.raises(CuttingRefusedError):
        record_cut(session, medium, 3, default_batch_size=10, actor="owner")
    trace = session.query(Event).filter_by(kind="order.corrected").one().payload
    assert trace["before"]["quantities"] == {"H-BLEU-S": 20, "H-BLEU-M": 10}


def test_a_started_cut_keeps_its_quantity(session: Session, order: ProductionOrder) -> None:
    _work(session, cutting_cards(session, order)[0], 1)
    with pytest.raises(OrderChangeError, match="error.cut"):
        _correct(session, order, {"H-BLEU-S": 5, "H-BLEU-M": 5})
    assert _quantities(order) == {"H-BLEU-S": 20, "H-BLEU-M": 10}
    _correct(session, order, {"H-BLEU-S": 20, "H-BLEU-M": 5})  # inchangée : acceptée
    assert _quantities(order) == {"H-BLEU-S": 20, "H-BLEU-M": 5}


def test_removing_the_last_uncut_size_ends_the_cutting(
    session: Session, order: ProductionOrder
) -> None:
    first, _ = cutting_cards(session, order)
    _work(session, first, 1, 5)
    record_cut(session, first, 20, default_batch_size=10, actor="owner")
    assert order.status is OrderStatus.CUTTING
    _correct(session, order, {"H-BLEU-M": 0})
    assert order.status is OrderStatus.IN_PRODUCTION


def test_all_cut_only_the_date_and_the_instructions_change(
    session: Session, order: ProductionOrder
) -> None:
    _cut_all(session, order)
    with pytest.raises(OrderChangeError, match="all_cut"):
        _correct(session, order, {"H-BLEU-L": 5})
    _correct(session, order, {}, due=date(2027, 1, 20))
    assert order.due_date == date(2027, 1, 20)


@pytest.mark.parametrize(
    ("quantities", "due", "key"),
    [
        ({"H-BLEU-S": 0, "H-BLEU-M": 0}, DUE, "empty"),
        ({"H-BLEU-S": -1}, DUE, "number"),
        ({}, date(2027, 1, 3), "past_due"),
    ],
)
def test_refused_corrections(
    session: Session, order: ProductionOrder, quantities: dict[str, int], due: date, key: str
) -> None:
    with pytest.raises(OrderChangeError, match=key):
        _correct(session, order, quantities, due=due)


def test_late_order_keeps_its_date(session: Session, order: ProductionOrder) -> None:
    _correct(session, order, {"H-BLEU-S": 21}, minute=60 * 24 * 30)
    assert order.due_date == DUE and _quantities(order)["H-BLEU-S"] == 21


def test_the_order_is_frozen_again_after_a_correction(
    session: Session, order: ProductionOrder
) -> None:
    _correct(session, order, {"H-BLEU-S": 25})
    order.lines[0].quantity = 3
    with pytest.raises(FrozenOrderError):
        session.flush()


def test_a_draft_is_corrected_without_any_card(session: Session, order: ProductionOrder) -> None:
    draft = create_order(session, SHOP, order.article, {"H-BLEU-S": 5}, DUE, actor="owner")
    _correct(session, draft, {"H-BLEU-S": 0, "H-BLEU-M": 6})
    assert _quantities(draft) == {"H-BLEU-M": 6} and cutting_cards(session, draft) == []


# Annuler -----------------------------------------------------------------------------
def test_cancel_stops_everything_and_keeps_finished_pieces(
    session: Session, order: ProductionOrder
) -> None:
    asm_s, fin_s, asm_m, _ = _cut_all(session, order)
    _work(session, asm_s, 21, 25)
    _work(session, fin_s, 26, 30)
    _follow(session, 31)
    _work(session, asm_m, 32)
    effects = cancel_effects(session, order)
    assert (effects.running, effects.kept, effects.pending, effects.started) == (1, 20, False, True)

    _cancel(session, order)

    assert order.status is OrderStatus.CANCELLED
    assert current_card(session, _amel(session)) is None and asm_m.status is CardStatus.TODO
    assert next_card(session, _amel(session), _at(61)) is None
    assert sum(kept_pieces(session, order).values()) == 20
    plan = current_plan(session)
    assert plan is not None and plan.assignments == []
    assert orders_with_lots(session) == []
    assert build_snapshot(session, _at(61), min_batches=5).cards == []
    with pytest.raises(PunchRefusedError):
        punch(session, "A1", PunchKind.CARD_START, at=_at(62), card_id=asm_m.id)
    with pytest.raises(OrderChangeError, match="closed"):
        _cancel(session, order, 63)


def test_cancelled_paused_work_does_not_come_back(session: Session, order: ProductionOrder) -> None:
    """Sortie pendant la coupe, commande annulée, retour : le lot ne reprend pas."""
    card = cutting_cards(session, order)[0]
    _work(session, card, 1)
    punch(session, "A1", PunchKind.EXIT, at=_at(5))
    _cancel(session, order, 10)
    punch(session, "A1", PunchKind.RETURN, at=_at(20))
    assert current_card(session, _amel(session)) is None and card.status is CardStatus.TODO


def test_cancel_updates_the_plan_to_validate(session: Session, order: ProductionOrder) -> None:
    other = create_order(session, SHOP, order.article, {"H-BLEU-S": 5}, DUE, actor="owner")
    launch_order(session, other, actor="owner")
    _follow(session, 1, validate=False)
    _cancel(session, order)
    plan = pending_plan(session)
    (left,) = cutting_cards(session, other)
    assert plan is not None and [a.card_id for a in plan.assignments] == [left.id]
    validate_plan(session, plan, at=_at(61), min_batches=5, actor="owner")


def test_cancel_waits_for_a_pending_shipment(session: Session, order: ProductionOrder) -> None:
    asm_s, fin_s, *_ = _cut_all(session, order)
    _work(session, asm_s, 21, 25)
    _work(session, fin_s, 26, 30)
    shipment = validate_shipment(session, order, actor="owner")
    assert shipment is not None
    with pytest.raises(OrderChangeError, match="pending"):
        _cancel(session, order)
    send_shipment(session, SHOP, shipment, actor="owner")
    _cancel(session, order)
    assert kept_pieces(session, order) == {}  # déjà parties


def test_a_suspended_order_can_be_cancelled(session: Session, order: ProductionOrder) -> None:
    card = cutting_cards(session, order)[0]
    open_blockage(session, BlockageCause.MATERIAL, at=_at(1), actor="owner", card_id=card.id)
    suspend_order(session, order, at=_at(2), actor="owner")
    _cancel(session, order)
    assert order.suspended_at is None and open_blockages(session) == []


# Écrans --------------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), shop=SHOP, clock=lambda: _at(60))
    create_all(app.state.engine)
    with app.state.session_factory() as session:
        _launched(session)
        session.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        yield c


def _post(client: TestClient, url: str, body: str = "") -> tuple[int, str]:
    response = client.post(url, content=body, headers=FORM)
    return response.status_code, response.headers.get("location", response.text)


def test_suspend_and_resume_on_screen(client: TestClient) -> None:
    assert _post(client, "/ordres/1/suspendre") == (303, "/ordres/1")
    assert translate("fr", "order.resume") in client.get("/ordres/1").text
    for url in ("/ordres", "/a-faire"):
        assert translate("fr", "orders.suspended") in client.get(url).text
    status, url = _post(client, "/ordres/1/reprendre", "liste=1")
    assert (status, url) == (303, "/a-faire?ouverte=1#commande-1")
    assert translate("fr", "order.suspend") in client.get("/ordres/1").text


def test_correct_on_screen(client: TestClient) -> None:
    assert 'value="2027-01-10"' in client.get("/ordres/1/corriger").text
    body = (
        "sku=H-BLEU-S&quantity=12&sku=H-BLEU-M&quantity=&color=BLEU&size=48&new_quantity=4"
        "&due_date=2027-01-15&instructions=Simple"
    )
    assert _post(client, "/ordres/1/corriger", body) == (303, "/ordres/1")
    page = client.get("/ordres/1").text
    assert "15/01/2027" in page and "Simple" in page and "H-BLEU-48" in page
    assert "H-BLEU-M" not in page


def test_refused_correction_keeps_what_was_typed(client: TestClient) -> None:
    status, page = _post(
        client,
        "/ordres/1/corriger",
        "sku=H-BLEU-S&quantity=17&sku=H-BLEU-M&quantity=10&due_date=2026-01-15&instructions=Voir",
    )
    assert status == 422 and 'value="17"' in page and ">Voir</textarea>" in page
    assert translate("fr", "form.error.past_due").split(".")[0] in page


def test_many_pieces_are_confirmed(client: TestClient) -> None:
    body = "sku=H-BLEU-S&quantity=600&due_date=2027-01-15&instructions="
    status, page = _post(client, "/ordres/1/corriger", body)
    assert status == 422 and 'name="many" type="checkbox" value="610"' in page
    assert _post(client, "/ordres/1/corriger", f"{body}&many=610")[0] == 303
    body = "sku=H-BLEU-S&quantity=600&due_date=2027-01-16&instructions="
    assert _post(client, "/ordres/1/corriger", body)[0] == 303  # nombre inchangé


def test_cancel_on_screen_asks_first(client: TestClient) -> None:
    page = client.get("/ordres/1/annuler").text
    assert translate("fr", "cancel.confirm") in page
    assert _post(client, "/ordres/1/annuler") == (303, "/ordres/1")
    assert translate("fr", "order_status.cancelled") in client.get("/ordres/1").text
    for url in ("/ordres/1/annuler", "/ordres/1/corriger"):
        assert client.get(url).headers["location"] == "/ordres/1"
    assert client.get("/plan").status_code == client.get("/a-faire").status_code == 200
