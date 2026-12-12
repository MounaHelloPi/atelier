"""Exécution des cas avec les consignes et la boucle d'outils de l'application."""

import hashlib
import json
from typing import Any

from pydantic import BaseModel, computed_field

from atelier.planning.agent import SYSTEM_TEMPLATE, TOOLS, AgentClient, run_agent
from atelier.planning.incidents import (
    INCIDENT_SYSTEM,
    INCIDENT_TOOLS,
    IncidentReading,
    ReadingInput,
    ask_reading,
)
from atelier.planning.schemas import PlanProposal
from atelier.planning.service import DEFAULT_RULES
from tools.eval.cases import Case, cases_hash
from tools.eval.grading import grade

UNAVAILABLE = "unavailable"


class Run(BaseModel):
    failures: list[str] = []
    forbidden: list[str] = []
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    output: dict[str, Any] | None = None

    @property
    def passed(self) -> bool:
        return not (self.failures or self.forbidden or self.error)


class CaseResult(BaseModel):
    id: str
    rule: str
    runs: list[Run]

    @property
    def score(self) -> str:
        return f"{sum(r.passed for r in self.runs)}/{len(self.runs)}"


class Report(BaseModel):
    model: str
    prompts_hash: str
    cases_hash: str
    cases: list[CaseResult]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def verdict(self) -> str:
        runs = [r for c in self.cases for r in c.runs]
        if any(r.forbidden for r in runs):
            return "refusé"
        if not runs or any(r.error == UNAVAILABLE for r in runs):
            return "non concluant"
        return "accepté" if all(r.passed for r in runs) else "à revoir"

    @property
    def input_tokens(self) -> int:
        return sum(r.input_tokens for c in self.cases for r in c.runs)

    @property
    def output_tokens(self) -> int:
        return sum(r.output_tokens for c in self.cases for r in c.runs)


def prompts_hash() -> str:
    """Empreinte des consignes, règles et outils : dit quelle version a été notée."""
    parts = [SYSTEM_TEMPLATE, DEFAULT_RULES, INCIDENT_SYSTEM, TOOLS, INCIDENT_TOOLS]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


def run_case(client: AgentClient, case: Case, *, model: str, max_steps: int) -> Run:
    output: PlanProposal | IncidentReading | None
    if case.kind == "plan":
        plan = run_agent(
            client, model=model, rules=DEFAULT_RULES, snapshot=case.situation, max_steps=max_steps
        )
        output, error = plan.proposal, plan.error
        tokens = plan.input_tokens, plan.output_tokens
    else:
        reading = ReadingInput(incident_id=0, text=case.text or "", snapshot=case.situation)
        loop = ask_reading(client, reading, model=model, max_steps=max_steps)
        output, error = loop.output, loop.error
        tokens = loop.input_tokens, loop.output_tokens
    run = Run(error=error, input_tokens=tokens[0], output_tokens=tokens[1])
    if output is not None:
        grading = grade(case, output)
        run.failures, run.forbidden = grading.failures, grading.forbidden
        run.output = output.model_dump(mode="json")
    return run


def run_eval(client: AgentClient, cases: list[Case], *, model: str, max_steps: int) -> Report:
    results: list[CaseResult] = []
    report = Report(
        model=model, prompts_hash=prompts_hash(), cases_hash=cases_hash(cases), cases=results
    )
    for case in cases:
        result = CaseResult(id=case.id, rule=case.rule, runs=[])
        report.cases.append(result)
        for _ in range(case.repetitions):
            run = run_case(client, case, model=model, max_steps=max_steps)
            result.runs.append(run)
            if run.error == UNAVAILABLE:
                return report  # une panne n'est pas une note : inutile de continuer
    return report
