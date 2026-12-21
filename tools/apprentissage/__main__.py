"""`python -m tools.apprentissage --semaine 2026-W51` : rapport des écarts d'une semaine.

Lit la base de l'atelier (`DATABASE_URL`), n'appelle jamais le modèle (ADR 0035)."""

import argparse
import re
from datetime import date, timedelta
from pathlib import Path

from atelier.config import load_settings
from atelier.db import make_engine, make_session_factory
from atelier.models import utcnow
from atelier.planning.learning import weekly_report
from tools.apprentissage.report import render


def _week(text: str) -> date:
    match = re.fullmatch(r"(\d{4})-W(\d{2})", text)
    if match is None:
        raise argparse.ArgumentTypeError("semaine attendue au format 2026-W51")
    try:
        return date.fromisocalendar(int(match[1]), int(match[2]), 1)
    except ValueError as err:
        raise argparse.ArgumentTypeError(str(err)) from err


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.apprentissage", description="Écarts entre plan proposé et validé"
    )
    today = utcnow().date()
    parser.add_argument(
        "--semaine",
        type=_week,
        default=today - timedelta(days=today.weekday()),
        help="semaine ISO, par exemple 2026-W51 (par défaut : la semaine en cours)",
    )
    parser.add_argument("--sortie", type=Path, help="fichier Markdown (par défaut : l'écran)")
    args = parser.parse_args(argv)

    engine = make_engine(load_settings().database_url)
    try:
        with make_session_factory(engine)() as session:
            text = render(weekly_report(session, args.semaine))
    finally:
        engine.dispose()
    if args.sortie:
        args.sortie.parent.mkdir(parents=True, exist_ok=True)
        args.sortie.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
