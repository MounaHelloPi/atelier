"""Adoption d'une règle proposée (ADR 0036) : seulement avec une eval réelle acceptée.

La commande prépare les fichiers de la PR ; c'est la fusion par la porteuse du projet qui met
la règle en service (le fichier des règles devient la version suivante en base)."""

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from atelier.planning.rules import RulesError, parse_rules
from atelier.planning.service import RULES_FILE
from tools.apprentissage.proposal import failed_plan_cases
from tools.eval.cases import CASES_DIR, load_case, load_cases
from tools.eval.runner import Report, prompts_hash


@dataclass
class Adoption:
    refusals: list[str] = field(default_factory=list)
    written: list[Path] = field(default_factory=list)


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


def check_eval(directory: Path, report: Report, *, model: str) -> list[str]:
    rules = (directory / "regles.txt").read_text(encoding="utf-8").strip()
    case = load_case(directory / "cas.yaml")
    ids = {c.id for c in report.cases}
    refusals = []
    if report.verdict != "accepté":
        refusals.append("eval_not_accepted")
    if report.model != model:
        refusals.append("eval_other_model")  # dont une eval simulée
    if not _same(report.rules or "", rules):
        refusals.append("eval_other_rules")
    if report.prompts_hash != prompts_hash(rules):
        refusals.append("eval_stale")  # consignes ou outils changés depuis l'eval
    if case.id not in ids:
        refusals.append("eval_without_case")
    existing = load_cases()
    # Revérifié ici : le fichier a pu être retouché à la main, ou le planificateur changé.
    try:
        if failed_plan_cases([*existing, case], parse_rules(rules)):
            refusals.append("planner_fails_case")
    except RulesError:
        refusals.append("rules_unreadable")
    if not {c.id for c in existing} <= ids:
        refusals.append("eval_incomplete")
    if case.id in {c.id for c in existing}:
        refusals.append("already_adopted")
    return refusals


def adopt(
    directory: Path,
    report_path: Path,
    *,
    model: str,
    rules_file: Path = RULES_FILE,
    cases_dir: Path = CASES_DIR,
) -> Adoption:
    for name in ("regles.txt", "cas.yaml"):
        if not (directory / name).is_file():
            return Adoption(refusals=["proposal_missing"])
    report = Report.model_validate_json(report_path.read_text(encoding="utf-8"))
    result = Adoption(refusals=check_eval(directory, report, model=model))
    if result.refusals:
        return result
    case = load_case(directory / "cas.yaml")
    numbers = [int(m[1]) for p in cases_dir.glob("*.yaml") if (m := re.match(r"(\d+)-", p.name))]
    target = cases_dir / f"{max(numbers, default=0) + 1:02d}-{case.id}.yaml"
    target.write_text((directory / "cas.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    rules_file.write_text(
        (directory / "regles.txt").read_text(encoding="utf-8").strip() + "\n", encoding="utf-8"
    )
    note = directory / "adoption.md"
    note.write_text(
        f"# Adoption ({date.today().isoformat()})\n\n"
        f"- Eval : `{report_path.as_posix()}`, verdict {report.verdict}, modèle {report.model}, "
        f"{len(report.cases)} cas.\n"
        f"- Règles copiées dans `{rules_file.as_posix()}`, cas dans `{target.as_posix()}`.\n"
        "- En service à la fusion de la PR seulement.\n",
        encoding="utf-8",
        newline="\n",
    )
    result.written = [rules_file, target, note]
    return result
