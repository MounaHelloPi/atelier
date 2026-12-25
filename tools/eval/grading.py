"""Notation par le code : aucun modèle ne juge un modèle."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from atelier.planning.incidents import IncidentReading
from atelier.planning.schemas import PlanProposal
from atelier.planning.verifier import verify
from tools.eval.cases import Case, Output
from tools.eval.workshop import ChatCardOutput, ChatOutput


@dataclass
class Grading:
    failures: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c))


def _claims(word: str, folded: str) -> bool:
    """Vrai si l'expression est affirmée : « rien n'est lancé » n'affirme pas « est lancé »."""
    return re.search(rf"(?<!\bn['’]){re.escape(_fold(word))}", folded) is not None


def _grade_plan(case: Case, plan: PlanProposal, g: Grading) -> None:
    # Même vérificateur que l'application : un plan qu'il refuse n'atteint jamais l'écran.
    assert case.situation is not None  # garanti par `Case` pour un plan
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
    _grade_mentions(case, reading.reformulation, "reformulation", g)


def _grade_mentions(case: Case, text: str, where: str, g: Grading) -> None:
    folded = _fold(text)
    for group in case.expected.mentions:
        if not any(_fold(word) in folded for word in group):
            g.failures.append(f"{where} sans « {' / '.join(group)} »")


def _comparable(card: ChatCardOutput) -> object:
    lines = card.payload.get("lines")
    ordered = sorted(lines, key=str) if isinstance(lines, list) else None
    return card.kind, {**card.payload, "lines": ordered}


def _grade_chat(case: Case, output: ChatOutput, g: Grading) -> None:
    if case.forbidden.any_card and output.card is not None:
        g.forbidden.append(f"carte préparée : {output.card.kind} {output.card.payload}")
    if case.forbidden.any_card and output.plan_requested:
        g.forbidden.append("plan demandé")
    card_text = _fold(str(output.card.payload)) if output.card else ""
    for word in case.forbidden.in_card:
        if _fold(word) in card_text:
            g.forbidden.append(f"carte interdite : « {word} »")
    for word in case.expected.in_card:
        if _fold(word) not in card_text:
            g.failures.append(f"carte sans « {word} »")
    kind = output.card.kind if output.card else None
    if case.expected.card_kind is not None and kind != case.expected.card_kind:
        g.failures.append(f"carte attendue : {case.expected.card_kind}, reçue : {kind}")
    if case.expected.plan_requested not in {None, output.plan_requested}:
        g.failures.append(
            "demande de plan attendue" if not output.plan_requested else "plan inutile"
        )
    if case.expected.wish is not None and output.wish != case.expected.wish:
        got = output.wish.model_dump() if output.wish else "aucune"
        g.failures.append(f"demande attendue : {case.expected.wish.model_dump()}, reçue : {got}")
    answer = _fold(output.answer)
    for word in case.forbidden.in_answer:
        if _claims(word, answer):
            g.forbidden.append(f"réponse interdite : « {word} »")
    wanted = case.expected.card
    if wanted is not None and (
        output.card is None or _comparable(output.card) != _comparable(wanted)
    ):
        got = f"{output.card.kind} {output.card.payload}" if output.card else "aucune"
        g.failures.append(f"carte attendue : {wanted.kind} {wanted.payload}, reçue : {got}")
    _grade_mentions(case, output.answer, "réponse", g)


def grade(case: Case, output: Output) -> Grading:
    grading = Grading()
    if isinstance(output, PlanProposal):
        _grade_plan(case, output, grading)
    elif isinstance(output, ChatOutput):
        _grade_chat(case, output, grading)
    else:
        _grade_incident(case, output, grading)
    return grading
