"""`python -m tools.eval` : note les consignes de l'agent. Mode d'emploi : tools/eval/README.md."""

import argparse
import json
import sys
from collections.abc import Callable
from datetime import datetime
from io import TextIOWrapper
from pathlib import Path

from atelier.config import load_settings
from atelier.planning.agent import AgentClient
from atelier.web_plan import default_agent_client
from tools.eval.cases import load_case, load_cases
from tools.eval.progress import ConsoleProgress
from tools.eval.report import render
from tools.eval.runner import run_eval


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[], AgentClient] = default_agent_client,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.eval", description="Eval des consignes")
    parser.add_argument("--a-blanc", action="store_true", help="valider les cas, sans appel")
    parser.add_argument("--cas", action="append", help="identifiant d'un cas (répétable)")
    parser.add_argument("--comparer", type=Path, help="rapport .json précédent")
    parser.add_argument("--regles", type=Path, help="règles à l'essai, pour cette eval seulement")
    parser.add_argument(
        "--cas-en-plus",
        type=Path,
        action="append",
        default=[],
        help="cas proposé hors de tools/eval/cas (répétable, ADR 0036)",
    )
    parser.add_argument("--sortie", type=Path, default=Path("docs/eval"))
    parser.add_argument("--nom", default=datetime.now().strftime("%Y-%m-%d-%H%M"))
    args = parser.parse_args(argv)

    cases = load_cases()
    for path in args.cas_en_plus:
        if not path.is_file():
            parser.error(f"cas absent : {path}")
        cases.append(load_case(path))
    if len({c.id for c in cases}) != len(cases):
        parser.error("deux cas ont le même identifiant")
    if args.cas:
        unknown = set(args.cas) - {c.id for c in cases}
        if unknown:
            parser.error(f"cas inconnu : {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c.id in args.cas]
    if args.a_blanc:
        print(f"{len(cases)} cas valides, {sum(c.repetitions for c in cases)} essais prévus.")
        return 0

    rules = None
    if args.regles:
        rules = args.regles.read_text(encoding="utf-8").strip() if args.regles.is_file() else ""
        if not rules:
            parser.error(f"fichier de règles absent ou vide : {args.regles}")
    # Lu avant les appels : un chemin faux ne doit pas faire payer une eval pour rien.
    previous = json.loads(args.comparer.read_text(encoding="utf-8")) if args.comparer else None
    settings = load_settings()
    report = run_eval(
        client_factory(),
        cases,
        model=settings.agent_model,
        max_steps=settings.agent_max_steps,
        rules=rules,
        progress=ConsoleProgress(cases),
    )
    text = render(report, previous=previous)
    args.sortie.mkdir(parents=True, exist_ok=True)
    (args.sortie / f"{args.nom}.md").write_text(text, encoding="utf-8", newline="\n")
    (args.sortie / f"{args.nom}.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(text)
    return 0 if report.verdict == "accepté" else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")  # console Windows
    sys.exit(main())
