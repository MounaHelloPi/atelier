"""Données de la simulation en ligne : `python -m tools.site_simulation`.

Écrit `site/donnees.js` à partir de la semaine de démo (`atelier.demo`) : codes d'ouvrières
seulement, aucun prénom. À relancer quand la semaine de démo ou `regles.txt` change.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from atelier.clock import from_local
from atelier.db import make_engine, make_session_factory
from atelier.demo import ARTICLES, MIN_BATCHES, OPERATIONS, RULES, TROUSERS, fill
from atelier.models import Base, Operation
from atelier.planning.service import build_snapshot
from atelier.punching import operation_time

NOW = datetime(2027, 1, 15, 9, 0)  # heure de l'atelier, le jour de la démo
OUTPUT = Path(__file__).resolve().parent.parent / "site" / "donnees.js"


def build_data() -> dict[str, Any]:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    at = from_local(NOW)
    with make_session_factory(engine)() as session:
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
    engine.dispose()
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
