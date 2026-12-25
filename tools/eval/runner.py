"""Exécution des cas avec les consignes et la boucle d'outils de l'application."""

import hashlib
import json
from typing import Any, Protocol

from pydantic import BaseModel, computed_field

from atelier.chat.agent import CHAT_SYSTEM, CHAT_TOOLS
from atelier.planning.agent import AGENT_EFFORT, SYSTEM_TEMPLATE, TOOLS, AgentClient, run_agent
from atelier.planning.incidents import (
    INCIDENT_SYSTEM,
    INCIDENT_TOOLS,
    ReadingInput,
    ask_reading,
)
from atelier.planning.service import DEFAULT_RULES
from tools.eval.cases import Case, Output, cases_hash
from tools.eval.grading import grade
from tools.eval.workshop import ask_chat

UNAVAILABLE = "unavailable"
# Le chat garde la cause exacte ; une réponse refusée ou incomplète, elle, se note.
CHAT_GRADED = {"refusal", "incomplete"}


class Run(BaseModel):
    failures: list[str] = []
    forbidden: list[str] = []
    error: str | None = None
    error_detail: str | None = None  # erreur exacte de l'API, si l'agent est injoignable
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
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
    rules: str | None = None  # règles à l'essai, sinon celles de l'application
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

    @property
    def cache_read_tokens(self) -> int:
        return sum(r.cache_read_tokens for c in self.cases for r in c.runs)

    @property
    def cache_write_tokens(self) -> int:
        return sum(r.cache_write_tokens for c in self.cases for r in c.runs)


class Progress(Protocol):
    """Suit l'eval essai par essai ; n'influence ni les notes ni le rapport."""

    def started(self, case: Case, attempt: int) -> None: ...

    def finished(self, run: Run, report: Report) -> None: ...


def prompts_hash(rules: str = DEFAULT_RULES) -> str:
    """Empreinte des consignes, règles et outils : dit quelle version a été notée."""
    parts = [SYSTEM_TEMPLATE, rules, INCIDENT_SYSTEM, TOOLS, INCIDENT_TOOLS]
    parts += [CHAT_SYSTEM, CHAT_TOOLS, AGENT_EFFORT]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


def run_case(
    client: AgentClient,
    case: Case,
    *,
    model: str,
    max_steps: int,
    rules: str = DEFAULT_RULES,
) -> Run:
    output: Output | None
    if case.kind == "chat":
        turn, output = ask_chat(
            client,
            case.text or "",
            case.screen or "/",
            model=model,
            max_steps=max_steps,
            waiting_plan=case.waiting_plan,
            machines=case.machines,
        )
        error = turn.outage
        if error is not None and error not in CHAT_GRADED:
            error = UNAVAILABLE
        detail = turn.outage_detail
        tokens = turn.tokens()
    elif case.kind == "plan":
        assert case.situation is not None
        plan = run_agent(
            client, model=model, rules=rules, snapshot=case.situation, max_steps=max_steps
        )
        output, error = plan.proposal, plan.error
        detail = plan.outage_detail
        tokens = plan.tokens()
    else:
        assert case.situation is not None
        reading = ReadingInput(incident_id=0, text=case.text or "", snapshot=case.situation)
        loop = ask_reading(client, reading, model=model, max_steps=max_steps)
        output, error = loop.output, loop.error
        detail = loop.outage_detail
        tokens = loop.tokens()
    run = Run(error=error, error_detail=detail, **tokens)
    if output is not None:
        grading = grade(case, output)
        run.failures, run.forbidden = grading.failures, grading.forbidden
        run.output = output.model_dump(mode="json")
    return run


def run_eval(
    client: AgentClient,
    cases: list[Case],
    *,
    model: str,
    max_steps: int,
    rules: str | None = None,
    progress: Progress | None = None,
) -> Report:
    used = DEFAULT_RULES if rules is None else rules
    results: list[CaseResult] = []
    report = Report(
        model=model,
        prompts_hash=prompts_hash(used),
        cases_hash=cases_hash(cases),
        rules=rules,
        cases=results,
    )
    for case in cases:
        result = CaseResult(id=case.id, rule=case.rule, runs=[])
        report.cases.append(result)
        for attempt in range(1, case.repetitions + 1):
            if progress is not None:
                progress.started(case, attempt)
            run = run_case(client, case, model=model, max_steps=max_steps, rules=used)
            result.runs.append(run)
            if progress is not None:
                progress.finished(run, report)
            if run.error == UNAVAILABLE:
                return report  # une panne n'est pas une note : inutile de continuer
    return report
