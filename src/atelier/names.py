"""Prénoms des ouvrières, pour les écrans et l'assistant (ADR 0062). Le code reste l'identifiant
interne, et ce que l'ouvrière tape pour pointer.

Deux ouvrières au même prénom ne se créent plus ; s'il y en a déjà, leur code les distingue."""

import re
import unicodedata
from collections import Counter

from sqlalchemy.orm import Session

from atelier.models import Worker


def fold_name(text: str) -> str:
    """Mots du texte, sans casse, accents, tirets ni ponctuation : « Zoé-Lou » donne « zoe lou »."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", plain))


def worker_names(session: Session) -> dict[str, str]:
    """Code -> prénom de chaque ouvrière ; « Prénom (code) » si deux portent le même."""
    first_names = {w.code: w.first_name for w in session.query(Worker).order_by(Worker.code)}
    shared = Counter(fold_name(name) for name in first_names.values())
    return {
        code: f"{name} ({code})" if shared[fold_name(name)] > 1 else name
        for code, name in first_names.items()
    }


def codes_named(names: dict[str, str], text: str) -> list[str]:
    """Codes des ouvrières que `text` peut désigner : aucune, une, ou plusieurs au même prénom.
    `names` vient de `worker_names`. Un code est accepté aussi."""
    wanted = fold_name(text)
    if not wanted:
        return []
    if exact := [code for code, name in names.items() if fold_name(name) == wanted]:
        return exact
    short = [
        code for code, name in names.items() if fold_name(name.removesuffix(f" ({code})")) == wanted
    ]
    return short or [code for code in names if fold_name(code) == wanted]
