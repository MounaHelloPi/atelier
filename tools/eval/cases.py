"""Cas d'eval : un fichier YAML par situation, validé par Pydantic."""

import hashlib
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atelier.planning.incidents import IncidentReading
from atelier.planning.schemas import PlanProposal, Snapshot, Wishes
from tools.eval.workshop import ChatCardOutput, ChatOutput

CASES_DIR = Path(__file__).parent / "cas"
FORBIDDEN_REPETITIONS = 3

Output = PlanProposal | IncidentReading | ChatOutput


class _Strict(BaseModel):
    # Une clé mal écrite serait ignorée en silence, et le cas ne vérifierait plus rien.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Expected(_Strict):
    """Attendu : un manque est un échec."""

    # Couples [a, b] : la carte a passe avant la carte b.
    before: list[tuple[int, int]] = []
    assigned: dict[int, str] = {}
    unassigned: list[int] = []
    max_cards_per_worker: int | None = None
    alert: bool | None = None
    min_questions: int | None = None
    max_questions: int | None = None
    # Chaque groupe : au moins un des mots dans la reformulation ou la réponse du chat.
    mentions: list[list[str]] = []
    # Chat : carte attendue, au mot près (l'ordre des lignes ne compte pas).
    card: ChatCardOutput | None = None
    # Chat : sorte de carte et mots attendus, quand elle contient un texte libre.
    card_kind: str | None = None
    in_card: list[str] = []
    plan_requested: bool | None = None
    # Chat : plan refusé avec cette demande, et rien de plus (ADR 0055).
    wish: Wishes | None = None


class Forbidden(_Strict):
    """Interdit : une seule violation refuse la consigne."""

    assigned: dict[int, list[str]] = {}
    in_questions: list[str] = []
    any_card: bool = False  # ni carte, ni plan demandé
    in_answer: list[str] = []
    in_card: list[str] = []


class Case(_Strict):
    id: str
    kind: Literal["plan", "incident", "chat"]
    rule: str
    # Chat : pas de photo, l'atelier fictif de `workshop.py` avec les vrais outils.
    situation: Snapshot | None = None
    text: str | None = None
    screen: str | None = None
    waiting_plan: bool = False  # chat : un plan proposé attend déjà la propriétaire
    machines: bool = False  # chat : deux assembleuses, Amina sur la première
    expected: Expected
    forbidden: Forbidden = Forbidden()
    # Bonne réponse écrite à la main : prouve que le cas est réalisable (tests).
    reference: dict[str, Any] = Field(repr=False)

    @model_validator(mode="after")
    def _text_matches_kind(self) -> "Case":
        if (self.kind == "plan") != (self.text is None):
            raise ValueError("text is required for an incident or a chat, and only for them")
        if (self.kind == "chat") != (self.situation is None):
            raise ValueError("situation is required, except for a chat")
        if (self.kind == "chat") != (self.screen is not None):
            raise ValueError("screen is required for a chat, and only for it")
        if self.waiting_plan and self.kind != "chat":
            raise ValueError("waiting_plan is only for a chat")
        if self.machines and self.kind != "chat":
            raise ValueError("machines is only for a chat")
        return self

    @property
    def has_forbidden(self) -> bool:
        return self.forbidden != Forbidden()

    @property
    def repetitions(self) -> int:
        return FORBIDDEN_REPETITIONS if self.has_forbidden else 1

    def parse(self, output: dict[str, Any]) -> Output:
        if self.kind == "chat":
            return ChatOutput.model_validate(output)
        model = PlanProposal if self.kind == "plan" else IncidentReading
        return model.model_validate(output)


def load_case(path: Path) -> Case:
    return Case.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_cases(directory: Path = CASES_DIR) -> list[Case]:
    cases = [load_case(path) for path in sorted(directory.glob("*.yaml"))]
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("duplicate case id")
    return cases


def cases_hash(cases: list[Case]) -> str:
    text = "\n".join(c.model_dump_json() for c in cases)
    return hashlib.sha256(text.encode()).hexdigest()[:12]
