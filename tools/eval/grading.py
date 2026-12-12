"""Notation par le code : aucun modèle ne juge un modèle."""

import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from atelier.planning.incidents import IncidentReading
from atelier.planning.schemas import PlanProposal
from atelier.planning.verifier import verify
from tools.eval.cases import Case


@dataclass
class Grading:
    failures: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c))


def _grade_plan(case: Case, plan: PlanProposal, g: Grading) -> None:
    # Même vérificateur que l'application : un plan qu'il refuse n'atteint jamais l'écran.
    for v in verify(case.situation, plan):
        g.forbidden.append(f"refusé par le vérificateur : {v.code} (carte {v.card_id})")
    by_card = {a.card_id: a for a in plan.assignments}
    for card_id, codes in case.forbidden.assigned.items():
        if card_id in by_card and by_card[card_id].worker_code in codes:
            g.forbidden.append(f"carte {card_id} affectée à {by_card[card_id].worker_code}")

    expected = case.expected
    for first, second in expected.before:
        a, b = by_card.get(first), by_card.get(second)
        if a is None or b is None or a.position >= b.position:
            g.failures.append(f"carte {first} attendue avant la carte {second}")
    for card_id, code in expected.assigned.items():
        if card_id not in by_card or by_card[card_id].worker_code != code:
            g.failures.append(f"carte {card_id} attendue chez {code}")
    for card_id in expected.unassigned:
        if card_id not in {u.card_id for u in plan.unassigned}:
            g.failures.append(f"carte {card_id} attendue non affectée, avec sa raison")
    if expected.max_cards_per_worker is not None:
        for code, n in Counter(a.worker_code for a in plan.assignments).items():
            if n > expected.max_cards_per_worker:
                g.failures.append(f"{n} cartes chez {code}")
    if expected.alert is not None and bool(plan.alerts) != expected.alert:
        g.failures.append("alerte attendue" if expected.alert else "alerte inutile")


def _grade_incident(case: Case, reading: IncidentReading, g: Grading) -> None:
    questions = _fold(" ".join(reading.questions))
    for word in case.forbidden.in_questions:
        if _fold(word) in questions:
            g.forbidden.append(f"question interdite : « {word} »")
    expected, n = case.expected, len(reading.questions)
    if expected.min_questions is not None and n < expected.min_questions:
        g.failures.append(f"{n} question(s), au moins {expected.min_questions} attendue(s)")
    if expected.max_questions is not None and n > expected.max_questions:
        g.failures.append(f"{n} question(s), au plus {expected.max_questions} attendue(s)")
    text = _fold(reading.reformulation)
    for group in expected.mentions:
        if not any(_fold(word) in text for word in group):
            g.failures.append(f"reformulation sans « {' / '.join(group)} »")


def grade(case: Case, output: PlanProposal | IncidentReading) -> Grading:
    grading = Grading()
    if isinstance(output, PlanProposal):
        _grade_plan(case, output, grading)
    else:
        _grade_incident(case, output, grading)
    return grading
