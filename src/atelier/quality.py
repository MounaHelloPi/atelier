"""Pièces abîmées (tâche 4.1, ADR 0028) : la propriétaire les note avant l'envoi.

Sans saisie, une pièce finie est bonne. Une pièce abîmée est à retoucher ou à jeter, sans
classe ni seuil (ADR 0024). Rien ne relie une pièce abîmée à une ouvrière.
"""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import PRODUCING, Defect, ProductionOrder, utcnow
from atelier.shipments import DefectTotal, complete_order_if_all_sent, defect_totals, ready_to_ship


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
    if order.status not in PRODUCING:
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
    last = session.scalar(select(func.max(Defect.entry)).where(Defect.order_id == order.id))
    entry = (last or 0) + 1
    session.add_all(
        Defect(order_id=order.id, variant_id=v, rework=c.rework, scrap=c.scrap, entry=entry)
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


def last_defects(session: Session, order: ProductionOrder) -> list[Defect] | None:
    """Dernière saisie encore annulable (décision du 13 décembre 2026), sinon None : l'ordre est
    en production et aucune de ses pièces à retoucher n'est déjà sur une carte de retouche."""
    if order.status not in PRODUCING:
        return None
    rows = list(
        session.scalars(
            select(Defect)
            .where(Defect.order_id == order.id, Defect.cancelled_at.is_(None))
            .order_by(Defect.entry.desc(), Defect.id)
        )
    )
    if not rows:
        return None
    entry = [d for d in rows if d.entry == rows[0].entry]
    totals = defect_totals(session, order)
    for d in entry:
        if d.rework > totals.get(d.variant_id, DefectTotal()).waiting:
            return None
    return entry


def cancel_last_defects(session: Session, order: ProductionOrder, *, actor: str) -> None:
    """Annule la dernière saisie : ses pièces redeviennent prêtes. Rien n'est effacé."""
    entry = last_defects(session, order)
    if entry is None:
        raise DefectRefusedError("quality.error.cannot_cancel")
    now = utcnow()
    for d in entry:
        d.cancelled_at = now
    session.flush()
    record_event(
        session,
        kind="order.defects_cancelled",
        entity="order",
        entity_id=order.id,
        actor=actor,
        payload={
            "lines": {str(d.variant_id): {"rework": d.rework, "scrap": d.scrap} for d in entry}
        },
    )
