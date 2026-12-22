"""Apprentissage à partir des écarts entre plan proposé et plan validé (ADR 0035, ADR 0036).

- `python -m tools.apprentissage --semaine 2026-W51` : rapport, aucun appel au modèle.
- `python -m tools.apprentissage proposer --semaine 2026-W51` : l'agent propose une règle et
  un cas d'eval, écrits dans `docs/apprentissage/2026-W51/` pour une PR. `--a-blanc` : montre
  ce qui serait envoyé, sans appel.
- `python -m tools.apprentissage demonstration` : la boucle jouée sur la semaine de démo, en
  mémoire, avec un agent simulé (ADR 0041).

Lit la base de l'atelier (`DATABASE_URL`, comme le serveur) sans rien y écrire."""

import argparse
import json
import re
import sys
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from atelier.config import load_settings
from atelier.db import make_engine, make_session_factory
from atelier.models import Worker, utcnow
from atelier.planning.agent import AgentClient
from atelier.planning.learning import weekly_report
from atelier.planning.service import DEFAULT_RULES
from atelier.web_plan import default_agent_client
from tools.apprentissage import adoption, demonstration, proposal
from tools.apprentissage.report import render

COMMANDS = ("rapport", "proposer", "adopter", "demonstration")


def _week(text: str) -> date:
    match = re.fullmatch(r"(\d{4})-W(\d{2})", text)
    if match is None:
        raise argparse.ArgumentTypeError("semaine attendue au format 2026-W51")
    try:
        return date.fromisocalendar(int(match[1]), int(match[2]), 1)
    except ValueError as err:
        raise argparse.ArgumentTypeError(str(err)) from err


def _label(start: date) -> str:
    year, week, _ = start.isocalendar()
    return f"{year}-W{week:02d}"


def _adopt(directory: Path, report: Path, *, model: str) -> int:
    result = adoption.adopt(directory, report, model=model)
    if result.refusals:
        print(f"Adoption refusée : {', '.join(result.refusals)}. Rien n'a été modifié.")
        return 1
    print("Fichiers prêts pour la PR (en service seulement à la fusion) :")
    for path in result.written:
        print(f"- {path.as_posix()}")
    print("Mettre à jour le nombre de cas attendu dans tests/test_eval.py.")
    return 0


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[], AgentClient] = default_agent_client,
) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if not args_list or args_list[0] not in COMMANDS:
        args_list.insert(0, "rapport")
    parser = argparse.ArgumentParser(
        prog="python -m tools.apprentissage", description="Écarts entre plan proposé et validé"
    )
    today = utcnow().date()
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--semaine",
        type=_week,
        default=today - timedelta(days=today.weekday()),
        help="semaine ISO, par exemple 2026-W51 (par défaut : la semaine en cours)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    report_cmd = sub.add_parser("rapport", parents=[common], help="rapport des écarts")
    report_cmd.add_argument("--sortie", type=Path, help="fichier Markdown (sinon : l'écran)")
    propose_cmd = sub.add_parser("proposer", parents=[common], help="proposition de règle")
    propose_cmd.add_argument("--a-blanc", action="store_true", help="aucun appel au modèle")
    propose_cmd.add_argument("--min-ecarts", type=int, default=proposal.MIN_CHANGES)
    propose_cmd.add_argument("--sortie", type=Path, default=Path("docs/apprentissage"))
    propose_cmd.add_argument(
        "--reponse",
        type=Path,
        help="réponse enregistrée (JSON) au lieu d'un appel : rejeu d'une trace, essai simulé",
    )
    adopt_cmd = sub.add_parser("adopter", help="préparer la PR d'une règle passée à l'eval")
    adopt_cmd.add_argument("dossier", type=Path, help="dossier de la proposition")
    adopt_cmd.add_argument("--eval", type=Path, required=True, help="rapport .json de l'eval")
    demo_cmd = sub.add_parser("demonstration", help="boucle sur la semaine de démo, sans appel")
    demo_cmd.add_argument("--sortie", type=Path, default=Path("docs/apprentissage/demo-simulee"))
    args = parser.parse_args(args_list)

    if args.command == "demonstration":
        result = demonstration.run(args.sortie)
        print(demonstration.summary(result))
        return 0 if result.outcome.accepted else 1
    settings = load_settings()
    if args.command == "adopter":
        return _adopt(args.dossier, args.eval, model=settings.agent_model)
    engine = make_engine(settings.database_url)
    try:
        with make_session_factory(engine)() as session:
            report = weekly_report(session, args.semaine)
            text = render(report)
            workers = session.query(Worker.code, Worker.first_name).all()
    finally:
        engine.dispose()

    rules = DEFAULT_RULES  # le fichier du dépôt, source des règles (ADR 0036)
    if args.command == "rapport":
        if args.sortie:
            args.sortie.parent.mkdir(parents=True, exist_ok=True)
            args.sortie.write_text(text, encoding="utf-8", newline="\n")
        else:
            print(text, end="")
        return 0

    if len(report.changes) < args.min_ecarts:
        print(
            f"{len(report.changes)} changement(s) cette semaine, il en faut {args.min_ecarts} : "
            "aucun appel au modèle."
        )
        return 0
    examples = proposal.select_examples(report)
    if args.a_blanc:
        print(proposal.first_message(rules, text, examples))
        print(f"\n{len(examples)} exemples ; aucun appel au modèle (--a-blanc).")
        return 0
    known = {"worker_codes": {code for code, _ in workers}, "first_names": {n for _, n in workers}}
    if args.reponse:
        data = json.loads(args.reponse.read_text(encoding="utf-8"))
        answer = data.get("proposal", data)  # une trace.json, ou la réponse seule
        if answer is None:
            print("La réponse enregistrée est vide : rien à rejouer.")
            return 1
        model = f"réponse enregistrée ({args.reponse.name})"
        outcome = proposal.replay(
            proposal.RuleProposal.model_validate(answer), rules=rules, report=report, **known
        )
    else:
        try:
            client = client_factory()
        except Exception:
            print("Pas de clé pour l'agent : aucun appel. Essayer --a-blanc.")
            return 1
        model = settings.agent_model
        outcome = proposal.propose(
            client, model=model, rules=rules, report=report, report_text=text, **known
        )
    directory = args.sortie / _label(args.semaine)
    paths = proposal.write(
        directory, outcome=outcome, model=model, rules_before=rules, report_text=text
    )
    if outcome.error:
        print(f"L'agent n'a pas répondu ({outcome.error}). Trace : {paths[1]}")
        return 1
    if outcome.proposal is not None and not outcome.proposal.rule_found:
        print(f"Aucune règle proposée : {outcome.proposal.explanation}")
        return 0
    if outcome.refusals:
        print(
            f"Proposition refusée par le code : {', '.join(outcome.refusals)}. Trace : {paths[1]}"
        )
        return 1
    print("Proposition écrite, à mettre en PR puis à passer à l'eval :")
    for path in paths:
        print(f"- {path.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
