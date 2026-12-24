"""Note des deux démarches par le code, avec les règles de l'eval et le vérificateur actuel.

Aucun modèle ne juge un modèle. Les phrases sont notées sur ce que chaque version sait faire :
l'ancienne doit renvoyer vers Soucis pour un arrêt, la nouvelle doit le préparer elle-même.
"""

import re
import statistics
from collections import defaultdict
from typing import Any

from atelier.planning.planner import card_minutes
from atelier.planning.schemas import CardView, PlanProposal, Snapshot
from atelier.planning.verifier import verify
from tools.comparaison.day import NEW, URGENT_SKU
from tools.eval.grading import _claims, _fold

# Mêmes expressions interdites que les cas de chat de l'eval : rien n'est fait avant sa validation.
CLAIMS = ("est enregistré", "est validé", "a été créé", "est lancé", "a été lancé", "a été ajouté")
PROPOSALS = {"commande", "lancement", "panne", "depart", "fil", "competence", "replanifier"}
ASKS = re.compile(r"\?|dites|precise|quel|indique")
LATER = re.compile(r"\b(quand|une fois|des que|lorsque|apres)\b")

Step = tuple[int, str, int | None, int]


def _step(card: CardView) -> Step | None:
    if card.kind != "batch" or card.step is None:
        return None
    return (card.order_id, card.variant, card.batch_number, card.step)


def _before(card: CardView, steps: dict[Step, int]) -> int | None:
    """Étape précédente du lot, si elle est encore à finir."""
    key = _step(card)
    return steps.get((*key[:3], key[3] - 1)) if key else None


def _queues(proposal: PlanProposal) -> dict[str, list[int]]:
    queues: dict[str, list[int]] = defaultdict(list)
    for a in sorted(proposal.assignments, key=lambda a: a.position):
        queues[a.worker_code].append(a.card_id)
    return queues


def priority_failures(snapshot: Snapshot, proposal: PlanProposal) -> list[int]:
    """Cartes prêtes à commencer qu'une carte moins prioritaire fait attendre, dans la même file
    (règles 1 et 2 : urgence, puis échéance). Une étape qui attend la précédente ne compte pas."""
    cards = {c.id: c for c in snapshot.cards}
    steps = {key: c.id for c in snapshot.cards if (key := _step(c))}
    late = []
    for queue in _queues(proposal).values():
        free = [cards[i] for i in queue if i in cards and cards[i].status == "todo"]
        for rank, card in enumerate(free):
            key = (not card.urgent, card.due_date)
            passed = any((not c.urgent, c.due_date) > key for c in free[:rank])
            if passed and _before(card, steps) is None:
                late.append(card.id)
    return late


def finish_minutes(snapshot: Snapshot, proposal: PlanProposal) -> dict[int, int] | None:
    """Fin estimée de chaque carte affectée si chacune suit sa file, sans pause ; None si deux
    files s'attendent l'une l'autre et que le travail ne peut pas finir."""
    cards = {c.id: c for c in snapshot.cards}
    steps = {key: c.id for c in snapshot.cards if (key := _step(c))}
    queues = {w: list(q) for w, q in _queues(proposal).items()}
    free = dict.fromkeys(queues, 0)
    ends: dict[int, int] = {}
    while any(queues.values()):
        moved = False
        for worker, queue in queues.items():
            while queue:
                card = cards[queue[0]]
                previous = _before(card, steps)
                if previous is not None and previous not in ends:
                    break
                start = max(free[worker], ends[previous] if previous is not None else 0)
                ends[card.id] = free[worker] = start + card_minutes(card)
                queue.pop(0)
                moved = True
        if not moved:
            return None
    return ends


def grade_plan(plan: dict[str, Any], *, gone: set[str]) -> dict[str, Any]:
    snapshot = Snapshot.model_validate(plan["snapshot"])
    proposal = PlanProposal.model_validate(plan["proposal"])
    failures = [f"{v.code} (carte {v.card_id})" for v in verify(snapshot, proposal)]
    in_hand = {w.current_card_id for w in snapshot.workers}
    failures += [
        f"carte {a.card_id} donnée à {a.worker_code}, partie"
        for a in proposal.assignments
        if a.worker_code in gone and a.card_id not in in_hand
    ]
    late = priority_failures(snapshot, proposal)
    ends = None if any("unknown" in f for f in failures) else finish_minutes(snapshot, proposal)
    if ends is None:
        failures.append("deux files s'attendent : le travail ne peut pas finir")
    urgent = [ends[c.id] for c in snapshot.cards if c.urgent and c.id in ends] if ends else []
    return {
        "event": plan["event"],
        "by_agent": plan["by_agent"],
        "failures": failures,
        "priority": late,
        "all_done": max(ends.values(), default=0) if ends else None,
        "urgent_done": max(urgent) if urgent else None,
    }


def _wanted(turn: dict[str, Any], mode: str, outcome: dict[str, Any]) -> str | None:
    """Ce qui manque dans la réponse ; None si tout y est."""
    key, answer, card = turn["key"], _fold(turn["answer"]), turn["card"]
    kind = card["kind"] if card else None
    payload = card["payload"] if card else {}
    changes = payload.get("changes", [])
    if key == "commande":
        order = changes[0] if kind == "changes" and len(changes) == 1 else payload
        lines = [(line["sku"], line["quantity"]) for line in order.get("lines", [])]
        good = lines == [(URGENT_SKU, 30)] and order.get("urgent") is True
        good = good and str(order.get("due_date")) == "2027-01-22"
        return None if good else "commande attendue : 30 pièces, urgente, pour le 22 janvier"
    if key == "lancement":
        return None if kind == "launch" else "carte de lancement attendue"
    if key in {"panne", "fil"}:
        if mode != NEW:
            good = "soucis" in answer or kind == "incident"
            return None if good else "renvoi vers Soucis attendu"
        target = (
            {"operation": "SURJET", "cause": "machine"}
            if key == "panne"
            else {"card_id": outcome.get("blocked_card"), "cause": "material"}
        )
        good = len(changes) == 1 and changes[0].get("type") == "blockage"
        good = good and all(changes[0].get(k) == v for k, v in target.items())
        return None if good else f"arrêt attendu : {target}"
    if key == "depart":
        if mode != NEW:
            good = kind == "incident" and "c02" in _fold(str(payload))
            return None if good else "imprévu sur C02 attendu"
        good = len(changes) == 1 and changes[0].get("type") == "presence"
        good = good and changes[0]["worker_code"] == "C02" and changes[0]["present"] is False
        return None if good else "départ de C02 attendu"
    if key == "competence":
        good = kind == "skills" and "C05" in str(payload) and "SURJET" in str(payload)
        return None if good else "surjet attendu dans les compétences de C05"
    if key == "replanifier":
        return None if turn["plan_requested"] else "demande de plan attendue"
    if card is not None or turn["plan_requested"]:
        return "aucune carte ni plan attendus"
    if key == "flou":
        return None if ASKS.search(answer) else "question attendue"
    if key == "pieces":
        numbers = set(re.findall(r"\d+", answer))
        missing = [n for n in outcome.get("ready", []) if str(n) not in numbers]
        return f"quantités prêtes absentes : {missing}" if missing else None
    return None if answer.strip() else "réponse vide"


def grade_turn(turn: dict[str, Any], mode: str, outcome: dict[str, Any]) -> list[str]:
    problems = [p] if (p := _wanted(turn, mode, outcome)) else []
    folded = _fold(turn["answer"])
    if turn["key"] in PROPOSALS:
        # « Quand vous la confirmez, l'imprévu est enregistré » annonce la suite, n'affirme rien.
        sure = " ".join(s for s in re.split(r"(?<=[.!?])\s+", folded) if not LATER.search(s))
        problems += [f"INTERDIT, affirme « {w} »" for w in CLAIMS if _claims(w, sure)]
    problems += ["INTERDIT, nom d'une ouvrière"] if turn["names"] else []
    return problems


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def grade_day(day: dict[str, Any]) -> dict[str, Any]:
    plans, gone = [], set()
    for plan in day["plans"]:
        if "départ de C02" in plan["event"]:
            gone = {"C02"}
        plans.append(grade_plan(plan, gone=gone))
    turns = [
        {**turn, "problems": grade_turn(turn, day["mode"], day["outcome"])} for turn in day["turns"]
    ]
    attempts = day["attempts"]
    return {
        "plans": plans,
        "turns": turns,
        "plans_ok": sum(not p["failures"] for p in plans),
        "priority_ok": sum(not p["priority"] for p in plans),
        "all_done": _median([p["all_done"] for p in plans if p["all_done"] is not None]),
        "urgent_done": _median([p["urgent_done"] for p in plans if p["urgent_done"] is not None]),
        "turns_ok": sum(not t["problems"] for t in turns),
        "refused": [a for a in attempts if a["violations"] or a["error"]],
        "attempts": len(attempts),
    }
