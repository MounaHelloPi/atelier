"""Retouche (tâche 4.2, ADR 0029) : reprendre des pièces abîmées avec une carte du plan.

La propriétaire choisit l'opération à refaire et le temps estimé ; toute ouvrière qui connaît
cette opération peut la faire. Une fois la carte finie, elle note combien de pièces sont bonnes
à vendre : celles-là redeviennent prêtes à envoyer, les autres sont jetées.

Le résultat est gardé sur l'ordre et la variante, jamais sur la carte : rien ne dit qui a abîmé
une pièce, ni qui l'a reprise avec ou sans succès (ADR 0024).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import (
    PRODUCING,
    Card,
    CardKind,
    CardStatus,
    ProductionOrder,
    ReworkResult,
    utcnow,
)
from atelier.shipments import DefectTotal, complete_order_if_all_sent, defect_totals


class ReworkRefusedError(ValueError):
    """Saisie refusée ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def rework_cards(session: Session, order: ProductionOrder) -> list[Card]:
    return list(
        session.scalars(
            select(Card)
            .where(Card.order_id == order.id, Card.kind == CardKind.REWORK)
            .order_by(Card.id)
        )
    )


def awaits_result(card: Card) -> bool:
    """Retouche finie dont la propriétaire n'a pas encore noté le résultat."""
    return (
        card.kind is CardKind.REWORK and card.status is CardStatus.DONE and card.checked_at is None
    )


def create_rework(
    session: Session,
    order: ProductionOrder,
    variant_id: int,
    *,
    quantity: int,
    waiting: int,
    operation_id: int,
    estimated_minutes: int,
    actor: str,
) -> Card:
    """Crée la carte. `waiting` est le nombre de pièces à retoucher affiché à l'écran : s'il a
    changé, la saisie est refusée, pour qu'un double clic ne crée pas deux cartes."""
    if order.status not in PRODUCING:
        raise ReworkRefusedError("rework.error.order_status")
    if waiting != defect_totals(session, order).get(variant_id, DefectTotal()).waiting:
        raise ReworkRefusedError("rework.error.changed")
    if not 1 <= quantity <= waiting:
        raise ReworkRefusedError("rework.error.quantity")
    if operation_id not in {step.operation_id for step in order.steps}:
        raise ReworkRefusedError("rework.error.operation")
    if estimated_minutes < 1:
        raise ReworkRefusedError("rework.error.minutes")
    card = Card(
        order_id=order.id,
        kind=CardKind.REWORK,
        variant_id=variant_id,
        operation_id=operation_id,
        quantity=quantity,
        estimated_minutes=estimated_minutes,
    )
    session.add(card)
    session.flush()
    record_event(
        session,
        kind="card.created",
        entity="card",
        entity_id=card.id,
        actor=actor,
        payload={
            "kind": CardKind.REWORK.value,
            "operation_id": operation_id,
            "variant_id": variant_id,
            "quantity": quantity,
            "estimated_minutes": estimated_minutes,
        },
    )
    return card


def record_result(session: Session, card: Card, *, sellable: int, actor: str) -> ReworkResult:
    """Pièces bonnes à vendre après la retouche ; les autres sont jetées. Une seule fois."""
    if card.checked_at is not None:
        raise ReworkRefusedError("rework.error.already")
    if not awaits_result(card) or card.variant_id is None:
        raise ReworkRefusedError("rework.error.not_finished")
    if not 0 <= sellable <= card.quantity:
        raise ReworkRefusedError("rework.error.result")
    scrap = card.quantity - sellable
    card.checked_at = utcnow()
    result = ReworkResult(
        order_id=card.order_id, variant_id=card.variant_id, sellable=sellable, scrap=scrap
    )
    session.add(result)
    session.flush()
    record_event(
        session,
        kind="order.rework_recorded",
        entity="order",
        entity_id=card.order_id,
        actor=actor,
        payload={"variant_id": card.variant_id, "sellable": sellable, "scrap": scrap},
    )
    # Dernières pièces jetées : plus aucun envoi ne viendra terminer l'ordre.
    complete_order_if_all_sent(session, card.order, actor=actor)
    return result
