"""Lecture de `regles.txt` par le code (ADR 0038).

Chaque ligne correspond à un critère connu ; une ligne inconnue, en double ou manquante est une
erreur : l'atelier ne suit jamais des règles différentes de celles qui sont écrites.
"""

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum


class Criterion(StrEnum):
    URGENT = "urgent"
    DUE_DATE = "due_date"
    LEAST_BUSY = "least_busy"
    FASTEST = "fastest"
    DELAY_ALERT = "delay_alert"


# Phrases reconnues, sans numéro, accents, majuscules ni ponctuation finale.
_PHRASES: dict[str, Criterion] = {
    "commande urgente d'abord": Criterion.URGENT,
    "puis commande urgente": Criterion.URGENT,
    "echeance la plus proche d'abord": Criterion.DUE_DATE,
    "puis echeance la plus proche": Criterion.DUE_DATE,
    "ouvriere competente la moins occupee": Criterion.LEAST_BUSY,
    "si l'echeance est menacee, la plus rapide": Criterion.FASTEST,
    "si les delais sont impossibles, alerter, ne pas reorganiser en silence": Criterion.DELAY_ALERT,
}
_RANKING = (Criterion.URGENT, Criterion.DUE_DATE)


class RulesError(ValueError):
    """Règles que le code ne sait pas suivre ; les listes disent quoi corriger."""

    def __init__(
        self, *, unknown: list[str], duplicated: list[Criterion], missing: list[Criterion]
    ) -> None:
        parts = [f"unknown: {unknown}", f"duplicated: {duplicated}", f"missing: {missing}"]
        super().__init__("; ".join(parts))
        self.unknown = unknown
        self.duplicated = duplicated
        self.missing = missing


@dataclass(frozen=True)
class Rules:
    """`ranking` : urgence et échéance, dans l'ordre du fichier. Les autres critères sont tenus
    par construction (`planner`) ; leur place dans le fichier est sans effet."""

    ranking: tuple[Criterion, ...]


def _normalize(line: str) -> str:
    text = re.sub(r"^\s*\d+\s*[.)]\s*", "", line).replace("’", "'").casefold()
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(plain.split()).rstrip(" .")


def parse_rules(text: str) -> Rules:
    found: list[Criterion] = []
    unknown: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        criterion = _PHRASES.get(_normalize(line))
        if criterion is None:
            unknown.append(line.strip())
        else:
            found.append(criterion)
    return _rules(found, unknown)


def _rules(found: list[Criterion], unknown: list[str]) -> Rules:
    duplicated = [c for c in Criterion if found.count(c) > 1]
    missing = [c for c in Criterion if c not in found]
    if unknown or duplicated or missing:
        raise RulesError(unknown=unknown, duplicated=duplicated, missing=missing)
    return Rules(ranking=tuple(c for c in found if c in _RANKING))
