"""L'agent propose une règle et un cas d'eval tirés des écarts de la semaine (ADR 0036).

Un seul appel au modèle, par la boucle d'outils de l'application, avec un seul outil de sortie.
Le code vérifie la proposition ; rien n'est écrit si elle est refusée, et rien n'entre en
service sans l'eval et la fusion d'une PR par la porteuse du projet.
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
from atelier.planning.learning import Example, WeekReport
from atelier.planning.schemas import PlanProposal, Snapshot
from tools.eval.cases import Case, load_cases
from tools.eval.grading import grade

SUBMIT = "submit_rule_proposal"
MIN_CHANGES = 3
EXAMPLES_PER_KIND = 3
MAX_RULES_LENGTH = 2000
# Codes donnés aux ouvrières des exemples : jamais dans une règle.
PSEUDONYM = re.compile(r"(?<![^\W_])C\d{2}(?![^\W_])")

SYSTEM = """Tu aides la propriétaire d'un atelier de confection à améliorer les règles en
français avec lesquelles tu construis le plan de travail.

Tu reçois les règles actuelles, le rapport des écarts de la semaine (ce que la propriétaire a
changé dans tes plans, calculé par le code) et quelques exemples : situation, plan proposé,
plan changé, motif éventuel. Dans les exemples, les ouvrières sont désignées par C01, C02…,
renumérotées à chaque exemple : ces codes ne désignent personne d'un exemple à l'autre.

Si les écarts montrent une habitude claire de la propriétaire, propose UNE modification des
règles (ajouter, reformuler ou déplacer une règle) et un cas d'eval qui la vérifie. Sinon,
réponds rule_found=false et dis pourquoi : ne force pas une règle.

Interdits, sans exception :
- aucune règle sur une ouvrière en particulier, aucun code, aucun prénom ;
- aucune note, aucun classement, aucun rendement, aucune comparaison entre ouvrières ;
- ne retire pas les contraintes vérifiées par le code (présence, compétence, ordre des
  opérations, carte en cours, blocage), et garde la règle « alerter, ne pas réorganiser en
  silence ».

Le cas d'eval suit ce format (kind « plan ») :
- id : identifiant court en minuscules avec des tirets, nouveau ;
- rule : la règle vérifiée, en une phrase ;
- situation : une photo de l'atelier, au même format que les exemples, avec des ouvrières
  C01, C02… et des données inventées, la plus petite possible ;
- expected : ce qu'une bonne réponse doit contenir, avec seulement ces clés : before (couples
  [carte a, carte b] : a passe avant b chez la même ouvrière), assigned ({carte: code}),
  unassigned ([cartes]), max_cards_per_worker, alert (vrai ou faux) ;
- forbidden (facultatif) : assigned ({carte: [codes interdits]}) ;
- reference : la bonne réponse complète, {"assignments": [{card_id, worker_code, position}],
  "unassigned": [{card_id, reason}], "alerts": []}.

Appelle {submit} une seule fois."""

_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "rule_found": {"type": "boolean"},
        "rules": {"type": "string", "description": "Texte complet des règles proposées."},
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
    """Sortie de l'agent, validée par Pydantic puis vérifiée par `check`."""

    rule_found: bool
    rules: str = Field(default="", max_length=MAX_RULES_LENGTH)
    explanation: str = Field(max_length=1500)
    case: dict[str, Any] | None = None


@dataclass
class Outcome:
    """`refusals` : codes des vérifications qui ont échoué ; vide si la proposition passe."""

    proposal: RuleProposal | None
    error: str | None
    refusals: list[str] = field(default_factory=list)
    case: Case | None = None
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


def check(
    proposal: RuleProposal,
    *,
    current_rules: str,
    worker_codes: set[str],
    first_names: set[str],
    known_case_ids: set[str],
) -> tuple[list[str], Case | None]:
    """Vérifications du code, toutes faites : la liste dit tout ce qui ne va pas."""
    refusals: list[str] = []
    rules = proposal.rules.strip()
    if " ".join(rules.split()) == " ".join(current_rules.split()):
        refusals.append("rules_unchanged")
    texts = f"{rules}\n{proposal.explanation}"
    codes = {c.casefold() for c in worker_codes}
    if _words(texts) & codes or contains_any_name(texts, first_names):
        refusals.append("names_worker")
    if PSEUDONYM.search(rules):
        refusals.append("rule_names_example_worker")
    if proposal.case is None:
        return [*refusals, "case_missing"], None
    try:
        case = Case.model_validate(proposal.case)
    except ValidationError:
        return [*refusals, "case_invalid"], None
    if case.kind != "plan" or case.situation is None:
        return [*refusals, "case_not_plan"], case
    if case.id in known_case_ids:
        refusals.append("case_duplicate")
    if not case.expected.model_dump(exclude_defaults=True):
        refusals.append("case_checks_nothing")
    if contains_any_name(case.model_dump_json(), first_names) or (
        codes & {w.code.casefold() for w in case.situation.workers}
    ):
        refusals.append("case_names_worker")
    try:
        reference = case.parse(case.reference)
    except ValidationError:
        return [*refusals, "reference_invalid"], case
    grading = grade(case, reference)  # passe aussi la bonne réponse au vérificateur
    if not isinstance(reference, PlanProposal) or grading.failures or grading.forbidden:
        refusals.append("reference_refused")
    return refusals, case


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
    outcome = Outcome(proposal=loop.output, error=loop.error, loop=loop)
    return judge(outcome, rules=rules, worker_codes=worker_codes, first_names=first_names)


def judge(
    outcome: Outcome, *, rules: str, worker_codes: set[str], first_names: set[str]
) -> Outcome:
    """Vérifications du code sur la sortie de l'agent, enregistrée ou fraîche."""
    if outcome.proposal is None or not outcome.proposal.rule_found:
        return outcome
    outcome.refusals, outcome.case = check(
        outcome.proposal,
        current_rules=rules,
        worker_codes=worker_codes,
        first_names=first_names,
        known_case_ids={c.id for c in load_cases()},
    )
    return outcome


def replay(
    answer: RuleProposal, *, rules: str, worker_codes: set[str], first_names: set[str]
) -> Outcome:
    """Réponse enregistrée (rejeu d'une trace, ou réponse simulée faute de crédit) : mêmes
    vérifications, aucun appel au modèle."""
    return judge(
        Outcome(proposal=answer, error=None),
        rules=rules,
        worker_codes=worker_codes,
        first_names=first_names,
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
    rules = outcome.proposal.rules.strip() + "\n"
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
