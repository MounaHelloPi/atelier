from datetime import date

import pytest
from sqlalchemy.orm import Session

from atelier.models import Article, Operation, OrderStatus, ProductionOrder, Variant
from atelier.orders import (
    FrozenOrderError,
    StepInput,
    UnknownSkuError,
    create_order,
    launch_order,
    save_tech_sheet,
    update_order_steps,
)
from atelier.shop import FakeShop, ShopUnavailableError

DUE = date(2027, 1, 10)


@pytest.fixture
def shop() -> FakeShop:
    return FakeShop(skus={"H-S": "active", "H-M": "archived", "H-L": "draft"})


@pytest.fixture
def article(session: Session) -> Article:
    a = Article(name="Hoodie")
    session.add(a)
    session.flush()
    return a


@pytest.fixture
def ops(session: Session) -> list[Operation]:
    items = [Operation(code="ASM", name="Assemblage"), Operation(code="FIN", name="Finition")]
    session.add_all(items)
    session.flush()
    return items


@pytest.fixture
def sheet(session: Session, article: Article, ops: list[Operation]) -> None:
    save_tech_sheet(
        session,
        article,
        instructions="Coutures doubles",
        steps=[
            StepInput(operation_id=ops[0].id, estimated_seconds_per_piece=300),
            StepInput(operation_id=ops[1].id, estimated_seconds_per_piece=120),
        ],
        actor="owner",
    )


def test_order_accepts_existing_skus_whatever_status(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = create_order(
        session, shop, article, {"H-S": 10, "H-M": 5, "H-L": 3}, DUE, urgent=True, actor="owner"
    )
    assert order.status is OrderStatus.DRAFT
    assert order.urgent is True
    assert sorted(line.quantity for line in order.lines) == [3, 5, 10]
    assert {v.sku for v in session.query(Variant)} == {"H-S", "H-M", "H-L"}


def test_order_refuses_unknown_sku_and_creates_nothing(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    with pytest.raises(UnknownSkuError) as err:
        create_order(session, shop, article, {"H-S": 10, "NOPE": 1}, DUE, actor="owner")
    assert err.value.skus == ["NOPE"]
    assert session.query(Variant).count() == 0


def test_order_refused_when_shop_unavailable(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    shop.available = False
    with pytest.raises(ShopUnavailableError):
        create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")


def test_order_refuses_non_positive_quantity(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    with pytest.raises(ValueError):
        create_order(session, shop, article, {"H-S": 0}, DUE, actor="owner")
    with pytest.raises(ValueError):
        create_order(session, shop, article, {}, DUE, actor="owner")


def test_order_receives_a_copy_of_the_sheet(
    session: Session, shop: FakeShop, article: Article, sheet: None, ops: list[Operation]
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    assert order.instructions == "Coutures doubles"
    assert [(s.operation_id, s.estimated_seconds_per_piece) for s in order.steps] == [
        (ops[0].id, 300),
        (ops[1].id, 120),
    ]


def test_draft_copy_is_editable_without_touching_the_sheet(
    session: Session, shop: FakeShop, article: Article, sheet: None, ops: list[Operation]
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    update_order_steps(
        session,
        order,
        [StepInput(operation_id=ops[0].id, estimated_seconds_per_piece=200)],
        instructions="Variante",
        actor="owner",
    )
    assert [s.estimated_seconds_per_piece for s in order.steps] == [200]
    assert [s.estimated_seconds_per_piece for s in article_sheet_steps(session, article)] == [
        300,
        120,
    ]


def test_editing_the_sheet_does_not_change_a_launched_order(
    session: Session, shop: FakeShop, article: Article, sheet: None, ops: list[Operation]
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    launch_order(session, order, actor="owner")
    save_tech_sheet(
        session,
        article,
        instructions="Nouvelle consigne",
        steps=[StepInput(operation_id=ops[1].id, estimated_seconds_per_piece=999)],
        actor="owner",
    )
    assert order.status is OrderStatus.LAUNCHED
    assert order.instructions == "Coutures doubles"
    assert [s.estimated_seconds_per_piece for s in order.steps] == [300, 120]


def test_launched_order_copy_is_frozen(
    session: Session, shop: FakeShop, article: Article, sheet: None, ops: list[Operation]
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    launch_order(session, order, actor="owner")
    with pytest.raises(FrozenOrderError):
        update_order_steps(
            session,
            order,
            [StepInput(operation_id=ops[0].id, estimated_seconds_per_piece=1)],
            instructions="x",
            actor="owner",
        )


def test_order_without_steps_cannot_be_launched(
    session: Session, shop: FakeShop, article: Article
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    with pytest.raises(ValueError):
        launch_order(session, order, actor="owner")
    assert order.status is OrderStatus.DRAFT


def test_sheet_refuses_duplicate_or_unknown_operation(
    session: Session, article: Article, ops: list[Operation]
) -> None:
    with pytest.raises(ValueError):
        save_tech_sheet(
            session,
            article,
            instructions="",
            steps=[
                StepInput(operation_id=ops[0].id, estimated_seconds_per_piece=10),
                StepInput(operation_id=ops[0].id, estimated_seconds_per_piece=10),
            ],
            actor="owner",
        )
    with pytest.raises(ValueError):
        save_tech_sheet(
            session,
            article,
            instructions="",
            steps=[
                StepInput(operation_id=9999, estimated_seconds_per_piece=10),
            ],
            actor="owner",
        )


def test_step_estimate_must_be_positive() -> None:
    with pytest.raises(ValueError):
        StepInput(operation_id=1, estimated_seconds_per_piece=0)


def article_sheet_steps(session: Session, article: Article) -> list:  # type: ignore[type-arg]
    from atelier.models import TechSheet

    sheet = session.query(TechSheet).filter_by(article_id=article.id).one()
    return list(sheet.steps)


def test_launched_copy_is_frozen_even_outside_the_service(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    launch_order(session, order, actor="owner")
    order.steps[0].estimated_seconds_per_piece = 1
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()


def test_launched_instructions_are_frozen_outside_the_service(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    launch_order(session, order, actor="owner")
    order.instructions = "autre"
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()


def test_sku_of_another_article_is_refused(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    other = Article(name="Autre")
    session.add(other)
    session.flush()
    create_order(session, shop, other, {"H-S": 1}, DUE, actor="owner")
    with pytest.raises(ValueError):
        create_order(session, shop, article, {"H-S": 1}, DUE, actor="owner")


def _launched(session: Session, shop: FakeShop, article: Article) -> ProductionOrder:
    order = create_order(session, shop, article, {"H-S": 10}, DUE, actor="owner")
    launch_order(session, order, actor="owner")
    session.commit()
    return order


def test_launched_steps_cannot_be_cleared(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = _launched(session, shop, article)
    order.steps.clear()
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()
    assert len(order.steps) == 2


def test_launched_step_cannot_be_deleted(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = _launched(session, shop, article)
    session.delete(order.steps[0])
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()


def test_launched_step_cannot_move_to_another_order(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = _launched(session, shop, article)
    draft = create_order(session, shop, article, {"H-S": 1}, DUE, actor="owner")
    session.commit()
    order.steps[0].order_id = draft.id
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()


def test_launched_order_cannot_be_deleted(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = _launched(session, shop, article)
    session.delete(order)
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()


def test_launched_quantities_and_article_are_frozen(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = _launched(session, shop, article)
    order.lines[0].quantity = 99
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()
    order.lines.clear()
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()
    other = Article(name="Autre")
    session.add(other)
    session.flush()
    order.article_id = other.id
    with pytest.raises(FrozenOrderError):
        session.flush()
    session.rollback()


def test_launched_due_date_and_urgency_stay_editable(
    session: Session, shop: FakeShop, article: Article, sheet: None
) -> None:
    order = _launched(session, shop, article)
    order.due_date = date(2027, 2, 1)
    order.urgent = True
    session.flush()
    assert order.urgent is True
