"""Suspendre, corriger ou annuler une commande déjà enregistrée (ADR 0067).

Suspendue : l'opération en cours se termine, rien d'autre ne commence. Corrigée : une couleur ou
une taille se change tant que sa coupe n'a pas commencé. Annulée : tout s'arrête, rien n'est effacé.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy.orm import Session

from atelier.blockages import close_blockage, open_blockages
from atelier.clock import workshop_day
from atelier.cutting import create_cutting_cards, cutting_cards, finish_cutting
from atelier.events import record_event
from atelier.models import (
    CLOSED_ORDERS,
    Card,
    CardStatus,
    KeptPiece,
    OrderLine,
    OrderStatus,
    ProductionOrder,
    PunchKind,
    Variant,
    Worker,
)
from atelier.orders import correcting, verify_quantities
from atelier.planning.service import withdraw_cards
from atelier.punching import punch, started_by
from atelier.shipments import pending_shipment, ready_to_ship
from atelier.shop import ShopGateway
from atelier.states import transition_card, transition_order


class OrderChangeError(ValueError):
    """Changement refusé ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def _check_open(order: ProductionOrder) -> None:
    if order.status in CLOSED_ORDERS:
        raise OrderChangeError("order_change.error.closed")


# Suspendre ---------------------------------------------------------------------------
def suspend_order(session: Session, order: ProductionOrder, *, at: datetime, actor: str) -> None:
    """Sans effet si elle l'est déjà. Le plan suivi garde ses cartes : elles reviennent seules à la
    reprise."""
    _check_open(order)
    if order.status is OrderStatus.DRAFT:
        raise OrderChangeError("order_change.error.draft")
    if order.suspended_at is None:
        order.suspended_at = at
        session.flush()
        _trace(session, order, "order.suspended", {}, actor)


def resume_order(session: Session, order: ProductionOrder, *, actor: str) -> None:
    _check_open(order)
    if order.suspended_at is not None:
        order.suspended_at = None
        session.flush()
        _trace(session, order, "order.resumed", {}, actor)


# Corriger ----------------------------------------------------------------------------
def started_cuts(session: Session, order: ProductionOrder) -> frozenset[int]:
    """Variantes dont la coupe a commencé : leur quantité ne se change plus."""
    return frozenset(
        c.variant_id
        for c in cutting_cards(session, order)
        if c.variant_id is not None
        and (c.status is not CardStatus.TODO or started_by(session, c) is not None)
    )


def accepts_new_pieces(order: ProductionOrder) -> bool:
    """Une fois toute la commande coupée, d'autres pièces sont une autre commande."""
    return order.status in {OrderStatus.DRAFT, OrderStatus.LAUNCHED, OrderStatus.CUTTING}


def correct_order(
    session: Session,
    shop: ShopGateway,
    order: ProductionOrder,
    *,
    due_date: date,
    instructions: str,
    quantities: Mapping[str, int],
    at: datetime,
    min_batches: int,
    actor: str,
) -> None:
    """`quantities` : pièces voulues par référence ; zéro la retire, une référence absente ne change
    pas. Tout est vérifié avant la première écriture."""
    _check_open(order)
    if due_date != order.due_date and due_date < workshop_day(at):
        raise OrderChangeError("form.error.past_due")
    if any(q < 0 for q in quantities.values()):
        raise OrderChangeError("form.error.number")
    before = {line.variant.sku: line for line in order.lines}
    changed = {
        sku: q for sku, q in quantities.items() if sku in before and before[sku].quantity != q
    }
    added = {sku: q for sku, q in quantities.items() if sku not in before and q > 0}
    started = started_cuts(session, order)
    if any(before[sku].variant_id in started for sku in changed):
        raise OrderChangeError("order_change.error.cut")
    if added and not accepts_new_pieces(order):
        raise OrderChangeError("order_change.error.all_cut")
    if not added and all(changed.get(sku) == 0 for sku in before):
        raise OrderChangeError("order_change.error.empty")
    known = verify_quantities(session, shop, order.article, added) if added else {}

    old = _content(order)
    launched = order.status is not OrderStatus.DRAFT
    removed = {before[sku].variant_id for sku, q in changed.items() if q == 0}
    cards = {c.variant_id: c for c in cutting_cards(session, order)}
    with correcting(session, order):
        order.due_date, order.instructions = due_date, instructions
        for sku, quantity in changed.items():
            line = before[sku]
            if quantity == 0:
                order.lines.remove(line)
            else:
                line.quantity = quantity
                if launched:
                    cards[line.variant_id].quantity = quantity
        lines = [
            OrderLine(
                variant=known.get(s) or Variant(article_id=order.article_id, sku=s), quantity=q
            )
            for s, q in added.items()
        ]
        order.lines.extend(lines)
    new = _content(order)
    if new == old:
        return
    if launched and lines:
        create_cutting_cards(
            session, order, actor=actor, variant_ids=[line.variant_id for line in lines]
        )
    if launched and removed:
        _withdraw_cuts(
            session, [cards[v] for v in removed], at=at, min_batches=min_batches, actor=actor
        )
        finish_cutting(session, order, actor=actor)
    _trace(session, order, "order.corrected", {"before": old, "after": new}, actor)


def _content(order: ProductionOrder) -> dict[str, object]:
    return {
        "due_date": order.due_date.isoformat(),
        "instructions": order.instructions,
        "quantities": {line.variant.sku: line.quantity for line in order.lines},
    }


def _withdraw_cuts(
    session: Session, cards: list[Card], *, at: datetime, min_batches: int, actor: str
) -> None:
    """Coupe jamais commencée, retirée : la carte reste, à zéro pièce et finie, car d'anciens plans
    la citent."""
    _release(session, cards, at=at, actor=actor)
    for card in cards:
        card.quantity, card.cut_quantity, card.status = 0, 0, CardStatus.DONE
        session.flush()
        record_event(session, kind="card.withdrawn", entity="card", entity_id=card.id, actor=actor)
    withdraw_cards(session, {c.id for c in cards}, at=at, min_batches=min_batches, actor=actor)


# Annuler -----------------------------------------------------------------------------
@dataclass(frozen=True)
class CancelEffects:
    """Ce que l'annulation va changer, montré avant de confirmer. Aucune ouvrière nommée."""

    running: int  # travaux en cours, arrêtés
    kept: int  # pièces finies pas encore envoyées, gardées à l'atelier
    pending: bool  # un envoi attend la boutique : à régler d'abord
    started: bool  # au moins une coupe commencée


def cancel_effects(session: Session, order: ProductionOrder) -> CancelEffects:
    cards = session.query(Card).filter_by(order_id=order.id)
    return CancelEffects(
        running=cards.filter_by(status=CardStatus.IN_PROGRESS).count(),
        kept=sum(ready_to_ship(session, order).values()),
        pending=pending_shipment(session, order) is not None,
        started=bool(started_cuts(session, order)),
    )


def cancel_order(
    session: Session, order: ProductionOrder, *, at: datetime, min_batches: int, actor: str
) -> None:
    """Annulation par la propriétaire, à tout moment avant la fin. Le travail en cours s'arrête, les
    pièces finies restent à l'atelier, celles déjà envoyées ne changent pas. Rien n'est effacé."""
    _check_open(order)
    if pending_shipment(session, order) is not None:
        raise OrderChangeError("order_change.error.pending")
    cards = [
        c
        for c in session.query(Card).filter_by(order_id=order.id).order_by(Card.id)
        if c.status is not CardStatus.DONE
    ]
    stopped = [c.id for c in cards if c.status is CardStatus.IN_PROGRESS]
    for card in cards:
        if card.status is CardStatus.IN_PROGRESS:
            holder = session.get_one(Worker, started_by(session, card))
            punch(session, holder.code, PunchKind.CARD_STOP, at=at, card_id=card.id, actor=actor)
        elif card.status is CardStatus.PAUSED:
            transition_card(session, card, CardStatus.TODO, actor=actor)
    kept = ready_to_ship(session, order)
    session.add_all(KeptPiece(order_id=order.id, variant_id=v, quantity=q) for v, q in kept.items())
    _release(session, cards, at=at, actor=actor)
    order.suspended_at = None
    transition_order(session, order, OrderStatus.CANCELLED, actor=actor)
    withdraw_cards(session, {c.id for c in cards}, at=at, min_batches=min_batches, actor=actor)
    payload = {"stopped_card_ids": stopped, "kept": {str(v): q for v, q in kept.items()}}
    _trace(session, order, "order.cancelled", payload, actor)


def _release(session: Session, cards: list[Card], *, at: datetime, actor: str) -> None:
    """Un blocage déclaré sur un travail qui n'existe plus est levé."""
    ids = {c.id for c in cards}
    for blockage in open_blockages(session):
        if blockage.card_id in ids:
            close_blockage(session, blockage, at=at, actor=actor)


def _trace(
    session: Session,
    order: ProductionOrder,
    kind: str,
    payload: Mapping[str, object],
    actor: str,
) -> None:
    record_event(
        session,
        kind=kind,
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload=dict(payload),
    )
