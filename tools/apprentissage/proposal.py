"""L'agent propose une règle et un cas d'eval tirés des écarts de la semaine (ADR 0036).

Un seul appel au modèle, par la boucle d'outils de l'application, avec un seul outil de sortie.
L'agent choisit des critères que le planificateur connaît (ADR 0041) ; le code écrit le texte des
règles, rejoue la semaine et tous les cas de plan, puis accepte ou refuse. Rien n'est écrit si la
proposition est refusée, et rien n'entre en service sans l'eval et la fusion d'une PR par la
porteuse du projet.
"""

import difflib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError

from atelier.names import contains_any_name
from atelier.planning.agent import AgentClient, LoopResult, run_tool_loop
from atelier.planning.learning import ChangeKind, Example, WeekReport
from atelier.planning.planner import build_plan
from atelier.planning.rules import (
    Criterion,
    Rules,
    RulesError,
    parse_rules,
    render_rules,
    rules_from_criteria,
)
from atelier.planning.schemas import CardView, PlannedCard, PlanProposal, Snapshot
from tools.eval.cases import Case, load_cases
from tools.eval.grading import grade

SUBMIT = "submit_rule_proposal"
MIN_CHANGES = 3
EXAMPLES_PER_KIND = 3

SYSTEM = """Tu aides la propriétaire d'un atelier de confection à améliorer les règles du
planificateur : un programme, pas toi, construit le plan à partir de critères fixes.

Tu reçois les règles actuelles, le rapport des écarts de la semaine (ce que la propriétaire a
changé dans les plans, calculé par le code) et quelques exemples : situation, plan proposé,
plan changé, motif éventuel. Dans les exemples, les ouvrières sont désignées par OUV01, OUV02…,
renumérotées à chaque exemple : ces codes ne désignent personne d'un exemple à l'autre.

Critères que le planificateur connaît, et aucun autre :
- urgent : les commandes urgentes d'abord ;
- due_date : l'échéance la plus proche d'abord. L'ordre entre urgent et due_date donne la
  priorité ; la place des autres critères est sans effet ;
- same_worker (facultatif) : l'étape suivante d'un lot reste à l'ouvrière de l'étape précédente,
  si elle est présente et compétente, et si l'échéance n'est pas menacée ;
- least_busy : l'ouvrière compétente la moins occupée ;
- fastest : si l'échéance est menacée, celle qui finit la carte le plus tôt ;
- delay_alert : alerter si les délais sont impossibles, sans réorganiser.
Seul same_worker peut être ajouté ou retiré ; les autres sont obligatoires.

Si les écarts montrent une habitude claire de la propriétaire que ces critères savent suivre,
propose UNE modification (la liste complète des critères) et un cas d'eval qui la vérifie.
Sinon, réponds rule_found=false et dis pourquoi : ne force pas une règle. Si l'habitude est
claire mais qu'aucun critère ne la suit, dis-le aussi : il faudra du code.

Interdits, sans exception :
- aucune règle sur une ouvrière en particulier, aucun code, aucun prénom ;
- aucune note, aucun classement, aucun rendement, aucune comparaison entre ouvrières ;
- n'invente pas de critère.

Le cas d'eval suit ce format (kind « plan ») :
- id : identifiant court en minuscules avec des tirets, nouveau ;
- rule : la règle vérifiée, en une phrase ;
- situation : une photo de l'atelier, au même format que les exemples, avec des ouvrières
  OUV01, OUV02… et des données inventées, la plus petite possible ; les règles actuelles doivent
  y échouer, les nouvelles y réussir ;
- expected : ce qu'une bonne réponse doit contenir, avec seulement ces clés : before (couples
  [carte a, carte b] : a passe avant b chez la même ouvrière), assigned ({carte: code}),
  unassigned ([cartes]), max_cards_per_worker, alert (vrai ou faux) ;
- forbidden (facultatif) : assigned ({carte: [codes interdits]}).

Appelle {submit} une seule fois."""

_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "rule_found": {"type": "boolean"},
        "criteria": {
            "type": "array",
            "items": {"type": "string", "enum": [c.value for c in Criterion]},
            "description": "Liste complète des critères, dans l'ordre. Vide sans règle.",
        },
        "explanation": {
            "type": "string",
            "description": "Ce qui change et quels écarts le justifient, sans code ni prénom.",
        },
        "case": {"type": "object", "description": "Cas d'eval, ou absent sans règle."},
    },
    "required": ["rule_found", "explanation"],
}
TOOLS: list[dict[str, Any]] = [
    {
        "name": SUBMIT,
        "description": "Rendre la proposition de règle et son cas d'eval, ou l'absence de règle.",
        "input_schema": _SCHEMA,
    }
]


class RuleProposal(BaseModel):
    """Sortie de l'agent, validée par Pydantic puis vérifiée par `check`. Les critères restent des
    textes ici : un critère inconnu est un refus tracé, pas une sortie illisible."""

    rule_found: bool
    criteria: list[str] = Field(default=[], max_length=20)
    explanation: str = Field(max_length=1500)
    case: dict[str, Any] | None = None


@dataclass
class Outcome:
    """`refusals` : codes des vérifications qui ont échoué ; vide si la proposition passe.
    `rules` : texte écrit par le code. `followed` : changements de la semaine que le planificateur
    retrouve seul, avec les règles actuelles puis proposées, sur `total`."""

    proposal: RuleProposal | None
    error: str | None
    refusals: list[str] = field(default_factory=list)
    case: Case | None = None
    rules: str = ""
    followed: tuple[int, int] = (0, 0)
    total: int = 0
    loop: LoopResult[RuleProposal] | None = None

    @property
    def accepted(self) -> bool:
        return (
            self.proposal is not None
            and self.proposal.rule_found
            and not self.error
            and not self.refusals
        )


def select_examples(report: WeekReport, per_kind: int = EXAMPLES_PER_KIND) -> list[Example]:
    """Les exemples avec un motif d'abord, puis les plus récents, `per_kind` par type."""
    chosen: list[Example] = []
    for kind in dict.fromkeys(e.kind for e in report.examples):
        same = [e for e in report.examples if e.kind is kind]
        ranked = sorted(
            enumerate(same), key=lambda p: (p[1].reason is None, -p[0])
        )  # avec motif, puis récent
        chosen += [e for _, e in ranked[:per_kind]]
    return chosen


def first_message(rules: str, report_text: str, examples: list[Example]) -> str:
    blocks = [
        f"Règles actuelles :\n{rules}",
        f"Rapport des écarts :\n{report_text}",
    ]
    for n, ex in enumerate(examples, start=1):
        data = {
            "type": ex.kind.value,
            "carte": ex.card_id,
            "motif": ex.reason,
            "situation": ex.situation.model_dump(mode="json"),
            "plan_propose": ex.proposed.model_dump(mode="json", exclude={"summary"}),
            "plan_change": ex.changed.model_dump(mode="json", exclude={"summary"}),
        }
        blocks.append(f"Exemple {n} :\n{json.dumps(data, ensure_ascii=False)}")
    return "\n\n".join(blocks)


def ask(
    client: AgentClient,
    *,
    model: str,
    rules: str,
    report_text: str,
    examples: list[Example],
) -> LoopResult[RuleProposal]:
    return run_tool_loop(
        client,
        model=model,
        system=SYSTEM.replace("{submit}", SUBMIT),
        first_message=first_message(rules, report_text, examples),
        tools=TOOLS,
        submit=SUBMIT,
        output_model=RuleProposal,
        snapshot=Snapshot(at=datetime(2000, 1, 1), workers=[], cards=[]),  # aucun outil de lecture
        max_steps=2,
    )


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold()))


def _placed(proposal: PlanProposal, card_id: int) -> PlannedCard | None:
    return next((a for a in proposal.assignments if a.card_id == card_id), None)


def previous_code(snapshot: Snapshot, plan: PlanProposal, card: CardView) -> str | None:
    """Code de celle qui fait (dans ce plan) ou a fait l'étape précédente du lot."""
    if card.kind != "batch" or card.step is None:
        return None
    lot = (card.order_id, card.variant, card.batch_number)
    for other in snapshot.cards:
        same_lot = (other.order_id, other.variant, other.batch_number) == lot
        if other.kind == "batch" and same_lot and other.step == card.step - 1:
            before = _placed(plan, other.id)
            return before.worker_code if before else None
    return card.previous_worker


def _is_followed(ex: Example, plan: PlanProposal) -> bool:
    wanted, got = _placed(ex.changed, ex.card_id), _placed(plan, ex.card_id)
    if wanted is None or got is None:
        return False
    if ex.kind is ChangeKind.NEW_RANK:
        return (wanted.worker_code, wanted.position) == (got.worker_code, got.position)
    if wanted.worker_code == got.worker_code:
        return True
    card = next(c for c in ex.situation.cards if c.id == ex.card_id)
    # Lot réuni comme elle l'a voulu, même si tout le lot va à une autre ouvrière.
    return (
        previous_code(ex.situation, ex.changed, card) == wanted.worker_code
        and previous_code(ex.situation, plan, card) == got.worker_code
    )


def followed(examples: list[Example], rules: Rules) -> int:
    """Changements de la propriétaire que le planificateur fait seul avec ces règles : même
    ouvrière (ou lot gardé dans les mêmes mains, si c'était l'effet du changement) et, pour une
    carte déplacée dans la file, même place."""
    return sum(_is_followed(ex, build_plan(ex.situation, rules)) for ex in examples)


def failed_plan_cases(cases: list[Case], rules: Rules) -> list[str]:
    """Cas de plan que le planificateur rate avec ces règles. Aucun appel au modèle."""
    failed = []
    for case in cases:
        if case.kind != "plan" or case.situation is None:
            continue
        grading = grade(case, build_plan(case.situation, rules))
        if grading.failures or grading.forbidden:
            failed.append(case.id)
    return failed


def _check_case(
    data: dict[str, Any] | None,
    *,
    worker_codes: set[str],
    first_names: set[str],
    known_case_ids: set[str],
) -> tuple[list[str], Case | None]:
    if data is None:
        return ["case_missing"], None
    try:
        # La bonne réponse est calculée ensuite par le planificateur, jamais prise à l'agent.
        case = Case.model_validate({**data, "reference": {}})
    except ValidationError:
        return ["case_invalid"], None
    if case.kind != "plan" or case.situation is None:
        return ["case_not_plan"], None
    refusals = []
    if case.id in known_case_ids:
        refusals.append("case_duplicate")
    if not case.expected.model_dump(exclude_defaults=True):
        refusals.append("case_checks_nothing")
    if contains_any_name(case.model_dump_json(), first_names) or (
        worker_codes & {w.code.casefold() for w in case.situation.workers}
    ):
        refusals.append("case_names_worker")
    return refusals, case


def check(
    proposal: RuleProposal,
    *,
    current_rules: str,
    worker_codes: set[str],
    first_names: set[str],
    known_cases: list[Case],
    examples: list[Example],
) -> Outcome:
    """Vérifications du code, toutes faites : la liste dit tout ce qui ne va pas."""
    outcome = Outcome(proposal=proposal, error=None, total=len(examples))
    codes = {c.casefold() for c in worker_codes}
    if _words(proposal.explanation) & codes or contains_any_name(proposal.explanation, first_names):
        outcome.refusals.append("names_worker")
    refusals, case = _check_case(
        proposal.case,
        worker_codes=codes,
        first_names=first_names,
        known_case_ids={c.id for c in known_cases},
    )
    outcome.refusals += refusals
    try:
        new = rules_from_criteria(proposal.criteria)
    except RulesError as err:
        problems = {
            "rule_unknown": err.unknown,
            "rule_duplicated": err.duplicated,
            "rule_missing": err.missing,
        }
        outcome.refusals += [code for code, found in problems.items() if found]
        return outcome
    outcome.rules = render_rules(new)
    current = parse_rules(current_rules)
    if new == current:
        outcome.refusals.append("rules_unchanged")
        return outcome
    if case is not None and case.situation is not None:
        reference = build_plan(case.situation, new).model_dump(mode="json")
        outcome.case = case.model_copy(update={"reference": reference})
        if failed_plan_cases([case], new):
            outcome.refusals.append("case_fails")
        if not failed_plan_cases([case], current):
            outcome.refusals.append("case_already_passes")
    outcome.refusals += [f"breaks_case:{i}" for i in failed_plan_cases(known_cases, new)]
    outcome.followed = (followed(examples, current), followed(examples, new))
    if outcome.followed[1] <= outcome.followed[0]:
        outcome.refusals.append("follows_no_change")
    return outcome


def propose(
    client: AgentClient,
    *,
    model: str,
    rules: str,
    report: WeekReport,
    report_text: str,
    worker_codes: set[str],
    first_names: set[str],
) -> Outcome:
    loop = ask(
        client,
        model=model,
        rules=rules,
        report_text=report_text,
        examples=select_examples(report),
    )
    if loop.output is None:
        return Outcome(proposal=None, error=loop.error, loop=loop)
    outcome = replay(
        loop.output, rules=rules, report=report, worker_codes=worker_codes, first_names=first_names
    )
    outcome.loop = loop
    return outcome


def replay(
    answer: RuleProposal,
    *,
    rules: str,
    report: WeekReport,
    worker_codes: set[str],
    first_names: set[str],
) -> Outcome:
    """Vérifications du code sur une réponse, fraîche ou enregistrée (rejeu d'une trace, ou
    réponse simulée faute de crédit) : aucun appel au modèle."""
    if not answer.rule_found:
        return Outcome(proposal=answer, error=None)
    return check(
        answer,
        current_rules=rules,
        worker_codes=worker_codes,
        first_names=first_names,
        known_cases=load_cases(),
        examples=report.examples,
    )


def _yaml(case: Case) -> str:
    data = case.model_dump(mode="json", exclude_defaults=True)
    data.setdefault("expected", {})
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def _trace(outcome: Outcome, model: str) -> dict[str, Any]:
    loop = outcome.loop
    return {
        "model": model,
        "error": outcome.error,
        "refusals": outcome.refusals,
        "changes_followed": {
            "current_rules": outcome.followed[0],
            "proposed_rules": outcome.followed[1],
            "total": outcome.total,
        },
        "proposal": outcome.proposal.model_dump(mode="json") if outcome.proposal else None,
        **(loop.tokens() if loop else {}),
        "transcript": loop.transcript if loop else [],
    }


def write(
    directory: Path,
    *,
    outcome: Outcome,
    model: str,
    rules_before: str,
    report_text: str,
) -> list[Path]:
    """Trace et rapport toujours ; règles, cas et explication seulement si tout passe."""
    directory.mkdir(parents=True, exist_ok=True)
    written = [directory / "rapport.md", directory / "trace.json"]
    written[0].write_text(report_text, encoding="utf-8", newline="\n")
    written[1].write_text(
        json.dumps(_trace(outcome, model), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if not outcome.accepted or outcome.proposal is None or outcome.case is None:
        return written
    rules = outcome.rules + "\n"
    diff = "".join(
        difflib.unified_diff(
            (rules_before.strip() + "\n").splitlines(keepends=True),
            rules.splitlines(keepends=True),
            "règles actuelles",
            "règles proposées",
        )
    )
    rules_path, case_path = directory / "regles.txt", directory / "cas.yaml"
    rules_path.write_text(rules, encoding="utf-8", newline="\n")
    case_path.write_text(_yaml(outcome.case), encoding="utf-8", newline="\n")
    note = directory / "proposition.md"
    note.write_text(
        "\n".join(
            [
                f"# Proposition de règle ({directory.name})",
                "",
                "Proposée par l'agent à partir des écarts de la semaine (ADR 0036). "
                "**Rien n'est en service** : la règle n'entre dans l'application qu'après "
                "l'eval et la fusion de la PR par la porteuse du projet.",
                "",
                f"Réponse : {model}.",
                "",
                "## Explication de l'agent",
                "",
                outcome.proposal.explanation.strip(),
                "",
                "## Règles : ce qui change",
                "",
                "```diff",
                diff.rstrip("\n"),
                "```",
                "",
                "## Effet calculé par le code sur la semaine",
                "",
                f"- Changements de la propriétaire que le planificateur retrouve seul : "
                f"{outcome.followed[0]} sur {outcome.total} avec les règles actuelles, "
                f"{outcome.followed[1]} sur {outcome.total} avec les règles proposées.",
                "- Tous les cas de plan existants passent encore ; le nouveau échoue avec les "
                "règles actuelles et passe avec les règles proposées.",
                "",
                f"## Cas d'eval `{outcome.case.id}`",
                "",
                outcome.case.rule,
                "",
                "## Avant de fusionner",
                "",
                "```",
                f"python -m tools.eval --regles {rules_path.as_posix()} "
                f"--cas-en-plus {case_path.as_posix()} --nom {directory.name}-regle "
                "--comparer <dernier rapport .json>",
                "```",
                "",
                "- Verdict « accepté » exigé, nouveau cas compris.",
                "- Puis, dans la même PR : `python -m tools.apprentissage adopter "
                f"{directory.as_posix()} --eval docs/eval/<rapport>.json` copie la règle dans "
                "`src/atelier/planning/regles.txt` et le cas dans `tools/eval/cas/` (refusé "
                "sans eval réelle acceptée, nouveau cas compris).",
                "- En service seulement à la fusion par la porteuse du projet.",
                "",
            ]
        ),
        encoding="utf-8",
        newline="\n",
    )
    return [*written, rules_path, case_path, note]
