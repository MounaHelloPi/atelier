"""Apprentissage à partir des écarts entre plan proposé et plan validé (ADR 0035, ADR 0036).

- `python -m tools.apprentissage --semaine 2026-W51` : rapport, aucun appel au modèle.
- `python -m tools.apprentissage proposer --semaine 2026-W51` : l'agent propose une règle et
  un cas d'eval, écrits dans `docs/apprentissage/2026-W51/` pour une PR. `--a-blanc` : montre
  ce qui serait envoyé, sans appel.

Lit la base de l'atelier (`DATABASE_URL`, comme le serveur) sans rien y écrire."""

import argparse
import re
import sys
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from atelier.config import load_settings
from atelier.db import make_engine, make_session_factory
from atelier.models import PlanningRules, Worker, utcnow
from atelier.planning.agent import AgentClient
from atelier.planning.learning import weekly_report
from atelier.planning.service import DEFAULT_RULES
from atelier.web_plan import default_agent_client
from tools.apprentissage import proposal
from tools.apprentissage.report import render

COMMANDS = ("rapport", "proposer")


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


def active_rules_text(session: Session) -> str:
    """Règles actives, lues sans rien écrire ; celles du code si la base n'en a pas encore."""
    rules = session.query(PlanningRules).filter_by(active=True).one_or_none()
    return rules.text if rules else DEFAULT_RULES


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
    args = parser.parse_args(args_list)

    settings = load_settings()
    engine = make_engine(settings.database_url)
    try:
        with make_session_factory(engine)() as session:
            report = weekly_report(session, args.semaine)
            text = render(report)
            rules = active_rules_text(session)
            workers = session.query(Worker.code, Worker.first_name).all()
    finally:
        engine.dispose()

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
    try:
        client = client_factory()
    except Exception:
        print("Pas de clé pour l'agent : aucun appel. Essayer --a-blanc.")
        return 1
    outcome = proposal.propose(
        client,
        model=settings.agent_model,
        rules=rules,
        report=report,
        report_text=text,
        worker_codes={code for code, _ in workers},
        first_names={name for _, name in workers},
    )
    directory = args.sortie / _label(args.semaine)
    paths = proposal.write(
        directory, outcome=outcome, model=settings.agent_model, rules_before=rules, report_text=text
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
