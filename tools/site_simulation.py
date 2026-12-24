"""Données de la simulation en ligne : `python -m tools.site_simulation`.

Écrit `site/donnees.js` à partir de la semaine de départ (`atelier.starting_data`) : codes
d'ouvrières seulement, aucun prénom. À relancer quand cette semaine ou `regles.txt` change.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from atelier.clock import from_local
from atelier.db import make_session_factory
from atelier.models import Operation
from atelier.planning.service import build_snapshot
from atelier.punching import operation_time
from atelier.starting_data import ARTICLES, MIN_BATCHES, OPERATIONS, RULES, TROUSERS, fill
from tools.scratch_database import scratch_database

NOW = datetime(2027, 1, 15, 9, 0)  # heure de l'atelier
OUTPUT = Path(__file__).resolve().parent.parent / "site" / "donnees.js"


def build_data() -> dict[str, Any]:
    at = from_local(NOW)
    with scratch_database() as engine, make_session_factory(engine)() as session:
        fill(session, at)
        snapshot = build_snapshot(session, at, min_batches=MIN_BATCHES)
        # Même temps par pièce que l'application : la fiche, puis la médiane après 5 lots.
        operations = {
            op.code: {
                "name": op.name,
                "seconds": operation_time(
                    session,
                    op.id,
                    estimated_seconds_per_piece=OPERATIONS[op.code][1],
                    min_batches=MIN_BATCHES,
                ).used_seconds_per_piece,
            }
            for op in session.query(Operation).order_by(Operation.id)
        }
    articles = {
        name: {"name": name, "steps": list(steps), "skus": [sku]}
        for sku, (name, steps) in ARTICLES.items()
    }
    articles["Pantalon large"] = {
        "name": "Pantalon large",
        "steps": list(ARTICLES[TROUSERS][1]),
        "skus": [
            f"PANT-LARGE-{color}-{size}"
            for color in ("BLANC", "NOIR", "BLEU")
            for size in range(46, 55, 2)
        ],
    }
    return {
        "at": NOW.isoformat(timespec="minutes"),
        "ranking": [c.value for c in RULES.ranking],
        "operations": operations,
        "articles": list(articles.values()),
        "snapshot": snapshot.model_dump(mode="json"),
    }


def main() -> None:
    body = json.dumps(build_data(), ensure_ascii=False, indent=1)
    OUTPUT.write_text(
        "/* Généré par `python -m tools.site_simulation` : ne pas modifier à la main. */\n"
        f'"use strict";\nconst DONNEES = {body};\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
