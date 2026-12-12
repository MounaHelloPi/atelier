"""Pièces abîmées (tâche 4.1, ADR 0028) : la propriétaire les note avant l'envoi.

Sans saisie, une pièce finie est bonne. Une pièce abîmée est à retoucher ou à jeter, sans
classe ni seuil (ADR 0024). Rien ne relie une pièce abîmée à une ouvrière.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Defect, OrderStatus, ProductionOrder
from atelier.shipments import complete_order_if_all_sent, ready_to_ship


class DefectRefusedError(ValueError):
    """Saisie refusée ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class DefectCount:
    """Saisie pour une variante ; `ready` est le nombre de pièces prêtes affiché à l'écran."""

    ready: int
    rework: int
    scrap: int


def record_defects(
    session: Session, order: ProductionOrder, counts: dict[int, DefectCount], *, actor: str
) -> None:
    """Note les pièces abîmées (variante -> saisie), tout ou rien.

    Si le nombre de pièces prêtes n'est plus celui de l'écran (double clic, lot fini entre
    temps), la saisie est refusée : sans cela, un double clic compterait les pièces deux fois.
    """
    if order.status is not OrderStatus.IN_PRODUCTION:
        raise DefectRefusedError("quality.error.order_status")
    if any(c.rework < 0 or c.scrap < 0 for c in counts.values()):
        raise DefectRefusedError("quality.error.quantity")
    noted = {v: c for v, c in counts.items() if c.rework or c.scrap}
    if not noted:
        raise DefectRefusedError("quality.error.empty")
    ready = ready_to_ship(session, order)
    for variant_id, count in noted.items():
        if count.ready != ready.get(variant_id, 0):
            raise DefectRefusedError("quality.error.changed")
        if count.rework + count.scrap > count.ready:
            raise DefectRefusedError("quality.error.too_many")
    session.add_all(
        Defect(order_id=order.id, variant_id=v, rework=c.rework, scrap=c.scrap)
        for v, c in noted.items()
    )
    session.flush()
    record_event(
        session,
        kind="order.defects_recorded",
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload={
            "lines": {str(v): {"rework": c.rework, "scrap": c.scrap} for v, c in noted.items()}
        },
    )
    # Dernières pièces jetées : plus aucun envoi ne viendra terminer l'ordre.
    complete_order_if_all_sent(session, order, actor=actor)
