"""Photo de l'atelier et plan ; une ouvrière y est désignée par son code."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MachineView(_Frozen):
    """Machine en marche (ADR 0060). Une machine en panne n'est pas dans la photo."""

    id: int
    operation: str | None  # None : la coupe
    worker: str | None = None  # habitude : celle qui l'a par défaut chaque jour
    used_by: str | None = None  # a un lot en cours dessus : la machine ne lui est pas reprise


class WorkerView(_Frozen):
    code: str
    # Présente et pas sortie (tâche 2.2) : seule une ouvrière présente peut être affectée.
    present: bool
    operations: list[str]
    can_cut: bool
    current_card_id: int | None = None
    # Sortie en cours (sans motif) : absente pour le plan, mais elle peut revenir dans la journée.
    out: bool = False

    @model_validator(mode="before")
    @classmethod
    def _old_trace(cls, data: Any) -> Any:
        """Les décisions du 25 décembre 2026 gardaient ici la machine : elles se rejouent encore."""
        if isinstance(data, dict) and "machine" in data:
            return {key: value for key, value in data.items() if key != "machine"}
        return data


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
    blocked: Literal["machine", "material", "instruction", "other", "suspended"] | None = None
    # Coupe seulement : travail qui suivra, pour l'alerte de délai du planificateur (ADR 0038).
    next: list[NextStep] = []
    # Lot dont l'étape précédente est finie : code de celle qui l'a faite, pour la
    # demande « un lot change trop de mains » (ADR 0050).
    previous_worker: str | None = None
    # Temps déjà passé sur ce lot, d'après les pointages (ADR 0070) ; 0 : pas commencé.
    worked_minutes: int = 0
    # Rang dans le travail choisi pour la journée (ADR 0042) ; None : pas choisie.
    choice: int | None = None


# Champs d'une carte qui ne servent qu'au code : l'agent ne les reçoit pas.
CODE_ONLY = frozenset({"next", "previous_worker", "choice", "worked_minutes"})


class Snapshot(_Frozen):
    at: datetime
    workers: list[WorkerView]
    cards: list[CardView]
    # La propriétaire a choisi le travail du jour : le reste attend. Faux : tout se planifie.
    chosen: bool = False
    machines: list[MachineView] = []

    def set_aside(self, card: CardView) -> bool:
        """Carte que la propriétaire n'a pas choisie pour aujourd'hui."""
        return self.chosen and card.choice is None


class Wishes(_Frozen):
    """Ce que la propriétaire a demandé en refusant un plan (ADR 0050). Vaut pour le plan suivant
    seulement : `regles.txt` ne change pas. La demande la plus récente est en tête."""

    first_orders: list[int] = []
    spared_workers: list[str] = []
    same_worker: bool = False

    def then(self, wish: "Wishes") -> "Wishes":
        """Un nouveau refus s'ajoute aux précédents : la première demande n'est pas perdue."""
        return Wishes(
            first_orders=list(dict.fromkeys([*wish.first_orders, *self.first_orders])),
            spared_workers=list(dict.fromkeys([*wish.spared_workers, *self.spared_workers])),
            same_worker=wish.same_worker or self.same_worker,
        )

    def allowed(self, able: list[str]) -> list[str]:
        """Celles à qui donner un travail : une ouvrière à soulager seulement s'il n'y a qu'elle."""
        return [code for code in able if code not in self.spared_workers] or able


NO_WISH = Wishes()


class PlannedCard(_Frozen):
    card_id: int
    worker_code: str = Field(min_length=1, max_length=16)
    position: int = Field(ge=0)


class UnassignedCard(_Frozen):
    card_id: int
    reason: str = Field(max_length=500)
    # Laissée en attente par la propriétaire (ADR 0042) ; seul le code pose cette marque.
    held: bool = False


class MachineUse(_Frozen):
    """Machine prise par une ouvrière dans ce plan (ADR 0060)."""

    machine_id: int
    worker_code: str = Field(min_length=1, max_length=16)


class PlanProposal(_Frozen):
    """Sortie de l'agent, validée par Pydantic puis vérifiée par le code."""

    assignments: list[PlannedCard]
    unassigned: list[UnassignedCard] = []
    alerts: list[str] = []
    summary: str = ""
    # Choisies par le code, jamais par l'agent.
    machines: list[MachineUse] = []


ViolationCode = Literal[
    "unknown_card",
    "unknown_worker",
    "absent",
    "skill",
    "machine",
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
