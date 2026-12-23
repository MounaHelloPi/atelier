"""Données échangées avec l'agent : codes d'ouvrières uniquement, jamais de nom."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class WorkerView(_Frozen):
    code: str
    # Présente et pas sortie (tâche 2.2) : seule une ouvrière présente peut être affectée.
    present: bool
    operations: list[str]
    can_cut: bool
    current_card_id: int | None = None
    # Sortie en cours (sans motif) : absente pour le plan, mais elle peut revenir dans la journée.
    out: bool = False


class NextStep(_Frozen):
    """Opération à venir d'une pièce encore à couper : ses lots n'existent pas encore."""

    operation: str
    minutes: int


class CardView(_Frozen):
    id: int
    kind: Literal["cutting", "batch", "rework"]
    order_id: int
    urgent: bool
    due_date: date
    variant: str
    operation: str | None = None
    step: int | None = None
    batch_number: int | None = None
    quantity: int
    status: Literal["todo", "in_progress", "paused"]
    estimated_minutes: int | None = None
    # Lot en pause (départ, ADR 0019) : code de l'ouvrière qui le reprendra.
    held_by: str | None = None
    # Blocage déclaré par la propriétaire (ADR 0026).
    blocked: Literal["machine", "material", "instruction", "other"] | None = None
    # Coupe seulement : travail qui suivra, pour l'alerte de délai du planificateur (ADR 0038).
    next: list[NextStep] = []
    # Lot dont l'étape précédente est finie : code de celle qui l'a faite, pour le critère
    # facultatif « même ouvrière » du planificateur (ADR 0041).
    previous_worker: str | None = None
    # Rang dans le travail choisi pour la journée (ADR 0042) ; None : pas choisie.
    choice: int | None = None


# Champs d'une carte qui ne servent qu'au code : l'agent ne les reçoit pas.
CODE_ONLY = frozenset({"next", "previous_worker", "choice"})


class Snapshot(_Frozen):
    at: datetime
    workers: list[WorkerView]
    cards: list[CardView]
    # La propriétaire a choisi le travail du jour : le reste attend. Faux : tout se planifie.
    chosen: bool = False

    def set_aside(self, card: CardView) -> bool:
        """Carte que la propriétaire n'a pas choisie pour aujourd'hui."""
        return self.chosen and card.choice is None


class PlannedCard(_Frozen):
    card_id: int
    worker_code: str = Field(min_length=1, max_length=16)
    position: int = Field(ge=0)


class UnassignedCard(_Frozen):
    card_id: int
    reason: str = Field(max_length=500)
    # Laissée en attente par la propriétaire (ADR 0042) ; seul le code pose cette marque.
    held: bool = False


class PlanProposal(_Frozen):
    """Sortie de l'agent, validée par Pydantic puis vérifiée par le code."""

    assignments: list[PlannedCard]
    unassigned: list[UnassignedCard] = []
    alerts: list[str] = []
    summary: str = ""


ViolationCode = Literal[
    "unknown_card",
    "unknown_worker",
    "absent",
    "skill",
    "operation_order",
    "duplicate",
    "forgotten",
    "in_progress_moved",
    "position",
    "paused_moved",
    "blocked",
]


class Violation(_Frozen):
    code: ViolationCode
    card_id: int | None = None
    worker_code: str | None = None
