"""Fiches techniques et ordres de fabrication (tâche 1.3).

La fiche est saisie une fois par article. Un ordre reçoit une copie de la fiche à sa
création ; la copie reste modifiable tant que l'ordre est en brouillon, puis elle est
figée au lancement : modifier la fiche ne change jamais un ordre lancé.
Un article n'a pas besoin d'exister dans la boutique : une référence bâtie sur l'article est
acceptée telle quelle, une autre doit être connue de la boutique (ADR 0064).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, UOWTransaction, object_session

from atelier.cutting import create_cutting_cards
from atelier.events import record_event
from atelier.models import (
    CLOSED_ORDERS,
    Article,
    Card,
    CardStatus,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    TechSheet,
    TechSheetStep,
    Variant,
)
from atelier.shop import ShopGateway
from atelier.states import transition_order
from atelier.variants import article_prefixes, in_prefixes, read_reference


class StepInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    operation_id: int
    estimated_seconds_per_piece: int = Field(gt=0)


class UnknownSkuError(LookupError):
    """SKU ni de l'article ni connus de la boutique, donc mal écrits : l'ordre n'est pas créé."""

    def __init__(self, skus: list[str]) -> None:
        super().__init__(", ".join(skus))
        self.skus = skus


class FrozenOrderError(RuntimeError):
    """La copie de la fiche d'un ordre lancé ne se modifie pas."""


def _check_steps(session: Session, steps: list[StepInput]) -> None:
    ids = [s.operation_id for s in steps]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate operation")
    known = {op.id for op in session.query(Operation).filter(Operation.id.in_(ids))}
    if set(ids) - known:
        raise ValueError("unknown operation")


def create_operation(session: Session, code: str, name: str, *, actor: str) -> Operation:
    code, name = code.strip().upper(), name.strip()
    if not code or not name:
        raise ValueError("empty operation")
    if session.query(Operation).filter_by(code=code).first() is not None:
        raise ValueError("duplicate operation code")
    op = Operation(code=code, name=name)
    session.add(op)
    session.flush()
    record_event(
        session,
        kind="operation.created",
        entity="operation",
        entity_id=op.id,
        actor=actor,
        payload={"code": code},
    )
    return op


def create_article(session: Session, name: str, *, actor: str) -> Article:
    name = name.strip()
    if not name:
        raise ValueError("empty article")
    article = Article(name=name)
    session.add(article)
    session.flush()
    record_event(
        session, kind="article.created", entity="article", entity_id=article.id, actor=actor
    )
    return article


def get_tech_sheet(session: Session, article: Article) -> TechSheet | None:
    return session.query(TechSheet).filter_by(article_id=article.id).one_or_none()


def save_tech_sheet(
    session: Session, article: Article, *, instructions: str, steps: list[StepInput], actor: str
) -> TechSheet:
    _check_steps(session, steps)
    sheet = get_tech_sheet(session, article)
    if sheet is None:
        sheet = TechSheet(article_id=article.id)
        session.add(sheet)
    sheet.instructions = instructions
    sheet.steps.clear()
    session.flush()
    sheet.steps.extend(
        TechSheetStep(
            position=i,
            operation_id=s.operation_id,
            estimated_seconds_per_piece=s.estimated_seconds_per_piece,
        )
        for i, s in enumerate(steps)
    )
    session.flush()
    record_event(
        session,
        kind="tech_sheet.saved",
        entity="tech_sheet",
        entity_id=sheet.id,
        actor=actor,
        payload={"article_id": article.id, "steps": len(steps)},
    )
    return sheet


def verify_quantities(
    session: Session, shop: ShopGateway, article: Article, quantities: dict[str, int]
) -> dict[str, Variant]:
    """Contrôles d'un ordre, sans écriture ; renvoie les variantes déjà connues, par SKU.
    La boutique n'est interrogée que pour une référence étrangère à l'article (ADR 0064)."""
    if not quantities or any(q <= 0 for q in quantities.values()):
        raise ValueError("quantities must be positive")
    existing = {v.sku: v for v in session.query(Variant).filter(Variant.sku.in_(quantities))}
    if any(v.article_id != article.id for v in existing.values()):
        raise ValueError("sku belongs to another article")

    prefixes = article_prefixes(session, article)
    foreign = [s for s in quantities if s not in existing and not in_prefixes(s, prefixes)]
    in_shop = [sku for sku in foreign if shop.check_sku(sku).exists]
    # Une référence de la boutique donne le début des autres couleurs et tailles demandées.
    sold = {r.prefix for sku in in_shop if (r := read_reference(sku))}
    unknown = sorted(s for s in foreign if s not in in_shop and not in_prefixes(s, sold))
    if unknown:
        raise UnknownSkuError(unknown)
    return existing


def create_order(
    session: Session,
    shop: ShopGateway,
    article: Article,
    quantities: dict[str, int],
    due_date: date,
    *,
    urgent: bool = False,
    actor: str,
) -> ProductionOrder:
    """Crée un ordre en brouillon. Toutes les références sont contrôlées avant toute écriture."""
    existing = verify_quantities(session, shop, article, quantities)

    order = ProductionOrder(article_id=article.id, due_date=due_date, urgent=urgent)
    sheet = get_tech_sheet(session, article)
    if sheet is not None:
        order.instructions = sheet.instructions
        order.steps = [
            OrderStep(
                position=s.position,
                operation_id=s.operation_id,
                estimated_seconds_per_piece=s.estimated_seconds_per_piece,
            )
            for s in sheet.steps
        ]
    for sku, qty in quantities.items():
        variant = existing.get(sku) or Variant(article_id=article.id, sku=sku)
        order.lines.append(OrderLine(variant=variant, quantity=qty))
    session.add(order)
    session.flush()
    record_event(
        session,
        kind="order.created",
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload={
            "quantities": dict(quantities),
            "due_date": due_date.isoformat(),
            "urgent": urgent,
        },
    )
    return order


def update_order_steps(
    session: Session,
    order: ProductionOrder,
    steps: list[StepInput],
    *,
    instructions: str,
    actor: str,
) -> None:
    if order.status is not OrderStatus.DRAFT:
        raise FrozenOrderError(order.id)
    _check_steps(session, steps)
    order.instructions = instructions
    order.steps.clear()
    session.flush()
    order.steps.extend(
        OrderStep(
            position=i,
            operation_id=s.operation_id,
            estimated_seconds_per_piece=s.estimated_seconds_per_piece,
        )
        for i, s in enumerate(steps)
    )
    session.flush()
    record_event(
        session,
        kind="order.steps_updated",
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload={"steps": len(steps)},
    )


def launch_order(session: Session, order: ProductionOrder, *, actor: str) -> None:
    if not order.steps:
        raise ValueError("order has no steps")
    transition_order(session, order, OrderStatus.LAUNCHED, actor=actor)
    create_cutting_cards(session, order, actor=actor)


def set_urgent(session: Session, order: ProductionOrder, urgent: bool, *, actor: str) -> None:
    """Rend un ordre urgent, ou retire l'urgence, même après le lancement. Le plan ne change
    qu'à la prochaine planification."""
    if order.status in CLOSED_ORDERS:
        raise ValueError("order is closed")
    if order.urgent is urgent:
        return
    order.urgent = urgent
    session.flush()
    record_event(
        session,
        kind="order.urgency_changed",
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload={"urgent": urgent},
    )


def undo_launch(session: Session, order: ProductionOrder, *, actor: str) -> None:
    """Annule un ordre lancé dont aucune carte n'a commencé. Il reste en base et au journal ;
    ses cartes ne sont plus proposées nulle part. Seulement pour défaire un lot (ADR 0039) ; la
    propriétaire annule avec `order_changes.cancel_order`."""
    cards = session.query(Card).filter_by(order_id=order.id)
    if any(card.status is not CardStatus.TODO for card in cards):
        raise ValueError("order has started")
    transition_order(session, order, OrderStatus.CANCELLED, actor=actor)


@contextmanager
def correcting(session: Session, order: ProductionOrder) -> Iterator[None]:
    """Seul passage pour changer un ordre lancé : la correction de la propriétaire (ADR 0067),
    qui vérifie elle-même ce qui est déjà coupé."""
    session.flush()
    session.info[_CORRECTING] = order.id
    try:
        yield
        session.flush()
    finally:
        del session.info[_CORRECTING]


_CORRECTING = "order_being_corrected"
_FROZEN_ORDER_ATTRS = ("article_id", "instructions", "steps", "lines")


@event.listens_for(Session, "before_flush")
def _refuse_frozen_order_changes(
    session: Session, _ctx: UOWTransaction, _instances: object
) -> None:
    """Dernier rempart : après le lancement, l'article, les quantités par variante et la copie
    de la fiche ne bougent plus, même hors du service. Échéance et urgence restent modifiables."""
    for obj in (*session.dirty, *session.deleted):
        if isinstance(obj, ProductionOrder):
            if not _is_launched_before(obj):
                continue
            if obj in session.deleted:
                raise FrozenOrderError(obj.id)
            state = inspect(obj)
            if any(state.attrs[a].history.has_changes() for a in _FROZEN_ORDER_ATTRS):
                raise FrozenOrderError(obj.id)
        elif isinstance(obj, OrderStep | OrderLine):
            if obj in session.dirty and not session.is_modified(obj):
                continue
            for order in _owning_orders(session, obj):
                if _is_launched_before(order):
                    raise FrozenOrderError(order.id)
    for obj in session.new:
        if isinstance(obj, OrderStep | OrderLine):
            for order in _owning_orders(session, obj):
                if _is_launched_before(order):
                    raise FrozenOrderError(order.id)


def _owning_orders(session: Session, obj: OrderStep | OrderLine) -> list[ProductionOrder]:
    """Ordres concernés : l'actuel et celui d'avant la modification (retrait compris)."""
    state = inspect(obj)
    ids = {obj.order_id, state.committed_state.get("order_id", obj.order_id)}
    orders = [o for i in ids if i is not None and (o := session.get(ProductionOrder, i))]
    if isinstance(obj, OrderStep):
        hist = state.attrs.order.history
        orders += [o for o in (*hist.added, *hist.deleted, *hist.unchanged) if o is not None]
    return orders


def _correction_of(order: ProductionOrder) -> int | None:
    session = object_session(order)
    return session.info.get(_CORRECTING) if session is not None else None


def _is_launched_before(order: ProductionOrder) -> bool:
    """Vrai seulement pour un ordre déjà enregistré comme lancé (pas pour une insertion)."""
    state = inspect(order)
    if order.id is not None and order.id == _correction_of(order):
        return False
    if state.pending or state.transient:
        return False
    hist = state.attrs.status.history
    previous = hist.deleted[0] if hist.deleted else order.status
    return previous is not None and previous is not OrderStatus.DRAFT
