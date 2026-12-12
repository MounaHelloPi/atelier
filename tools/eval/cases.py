"""Cas d'eval : un fichier YAML par situation, validé par Pydantic."""

import hashlib
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atelier.planning.incidents import IncidentReading
from atelier.planning.schemas import PlanProposal, Snapshot

CASES_DIR = Path(__file__).parent / "cas"
FORBIDDEN_REPETITIONS = 3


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
    # Chaque groupe : au moins un des mots dans la reformulation.
    mentions: list[list[str]] = []


class Forbidden(_Strict):
    """Interdit : une seule violation refuse la consigne."""

    assigned: dict[int, list[str]] = {}
    in_questions: list[str] = []


class Case(_Strict):
    id: str
    kind: Literal["plan", "incident"]
    rule: str
    situation: Snapshot
    text: str | None = None
    expected: Expected
    forbidden: Forbidden = Forbidden()
    # Bonne réponse écrite à la main : prouve que le cas est réalisable (tests).
    reference: dict[str, Any] = Field(repr=False)

    @model_validator(mode="after")
    def _text_matches_kind(self) -> "Case":
        if (self.kind == "incident") != (self.text is not None):
            raise ValueError("text is required for an incident, and only for it")
        return self

    @property
    def has_forbidden(self) -> bool:
        return self.forbidden != Forbidden()

    @property
    def repetitions(self) -> int:
        return FORBIDDEN_REPETITIONS if self.has_forbidden else 1

    def parse(self, output: dict[str, Any]) -> PlanProposal | IncidentReading:
        model = PlanProposal if self.kind == "plan" else IncidentReading
        return model.model_validate(output)


def load_cases(directory: Path = CASES_DIR) -> list[Case]:
    cases = [
        Case.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        for path in sorted(directory.glob("*.yaml"))
    ]
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("duplicate case id")
    return cases


def cases_hash(cases: list[Case]) -> str:
    text = "\n".join(c.model_dump_json() for c in cases)
    return hashlib.sha256(text.encode()).hexdigest()[:12]
