"""Prénoms d'ouvrières dans un texte libre (ADR 0022) : le modèle et le journal ne reçoivent
que des codes. La comparaison ignore la casse, les accents et les tirets ; un prénom de
plusieurs mots doit apparaître en entier, à la suite."""

import re
import unicodedata
from collections.abc import Iterable

from sqlalchemy.orm import Session

from atelier.models import Worker


def _words(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", plain)


def contains_any_name(text: str, names: Iterable[str]) -> bool:
    """Vrai si l'un des prénoms apparaît en entier dans le texte, en mots entiers."""
    padded = f" {' '.join(_words(text))} "
    for first_name in names:
        name = _words(first_name)
        if name and f" {' '.join(name)} " in padded:
            return True
    return False


def contains_worker_name(session: Session, text: str) -> bool:
    """Vrai si le texte contient le prénom d'une ouvrière (active ou non)."""
    return contains_any_name(text, (n for (n,) in session.query(Worker.first_name)))
