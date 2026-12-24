"""Planificateur en code (tâche 7.2, ADR 0038) : priorités, choix, alertes, règles du fichier."""

import random
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from atelier.planning.planner import build_plan
from atelier.planning.rules import Criterion, Rules, RulesError, parse_rules, render_rules
from atelier.planning.schemas import (
    NO_WISH,
    CardView,
    NextStep,
    PlanProposal,
    Snapshot,
    Wishes,
    WorkerView,
)
from atelier.planning.service import DEFAULT_RULES
from atelier.planning.verifier import verify
from tools.eval.cases import Case, load_cases
from tools.eval.grading import grade

AT = datetime(2027, 1, 11, 7, 0)  # lundi, 8 h à Tunis
RULES = parse_rules(DEFAULT_RULES)
PLAN_CASES = [c for c in load_cases() if c.kind == "plan"]


def worker(code: str = "C01", **extra: Any) -> WorkerView:
    base = {"code": code, "present": True, "operations": ["ASM"], "can_cut": True}
    return WorkerView.model_validate(base | extra)


def card(card_id: int, **extra: Any) -> CardView:
    base: dict[str, Any] = {
        "id": card_id,
        "kind": "batch",
        "order_id": card_id,
        "urgent": False,
        "due_date": date(2027, 1, 20),
        "variant": "ROBE-M",
        "operation": "ASM",
        "step": 1,
        "batch_number": 1,
        "quantity": 10,
        "status": "todo",
        "estimated_minutes": 60,
    }
    return CardView.model_validate(base | extra)


def cutting(card_id: int, **extra: Any) -> CardView:
    base = {"kind": "cutting", "operation": None, "step": None, "batch_number": None}
    return card(card_id, **(base | {"estimated_minutes": None} | extra))


def plan(
    cards: list[CardView], *workers: WorkerView, rules: Rules = RULES, wishes: Wishes = NO_WISH
) -> PlanProposal:
    snapshot = Snapshot(at=AT, workers=list(workers) or [worker()], cards=cards)
    proposal = build_plan(snapshot, rules, wishes=wishes)
    assert verify(snapshot, proposal) == []
    return proposal


def order_of(proposal: PlanProposal, code: str = "C01") -> list[int]:
    mine = [a for a in proposal.assignments if a.worker_code == code]
    return [a.card_id for a in sorted(mine, key=lambda a: a.position)]


@pytest.mark.parametrize("case", PLAN_CASES, ids=lambda c: c.id)
def test_every_plan_case_of_the_eval_passes(case: Case) -> None:
    assert case.situation is not None
    grading = grade(case, build_plan(case.situation, RULES))
    assert grading.failures == [] and grading.forbidden == []


def test_urgent_batch_comes_before_an_ordinary_cut() -> None:
    assert order_of(plan([cutting(1), card(2, urgent=True)])) == [2, 1]


def test_cut_comes_first_at_equal_priority() -> None:
    assert order_of(plan([card(1), cutting(2)])) == [2, 1]


def test_running_then_paused_cards_keep_their_place() -> None:
    cards = [
        card(1, urgent=True),
        card(2, status="paused", held_by="C01"),
        card(3, status="in_progress"),
    ]
    assert order_of(plan(cards, worker(current_card_id=3))) == [3, 2, 1]


def test_paused_card_of_an_absent_worker_waits_behind_urgent_work() -> None:
    cards = [card(1, status="paused", held_by="C02"), card(2, urgent=True)]
    assert order_of(plan(cards, worker(), worker("C02", present=False))) == [2, 1]


def test_ready_work_comes_before_an_urgent_step_that_must_wait() -> None:
    """L'étape 2, urgente, attend 300 minutes : les finisseuses font d'abord ce qui est prêt."""
    cards = [
        card(1, urgent=True, order_id=1, estimated_minutes=300),
        card(2, urgent=True, order_id=1, operation="FIN", step=2, estimated_minutes=10),
        card(3, order_id=2, operation="FIN", estimated_minutes=100),
        card(4, order_id=3, operation="FIN", estimated_minutes=100),
    ]
    finishers = [worker(c, operations=["FIN"], can_cut=False) for c in ("C02", "C03")]
    proposal = plan(cards, worker(), *finishers)
    assert order_of(proposal, "C02") == [3, 2]
    assert order_of(proposal, "C03") == [4]


def test_nobody_waits_while_an_urgent_card_is_ready() -> None:
    """La journée du 24 décembre : C05 gardait la finition du lot 1 et ne faisait rien, alors que
    l'assemblage du lot 3, urgent aussi, était prêt."""
    cards = [
        card(
            10 * lot + step,
            order_id=9,
            urgent=True,
            batch_number=lot,
            step=step,
            operation=operation,
            estimated_minutes=minutes,
        )
        for lot in (1, 2, 3)
        for step, operation, minutes in ((1, "ASM", 160), (2, "SUR", 85), (3, "FIN", 85))
    ]
    team = [
        worker("C01", operations=["ASM", "SUR"]),
        worker("C03", operations=["ASM", "SUR"]),
        worker("C04", operations=["FIN", "SUR"]),
        worker("C05", operations=["ASM", "FIN"]),
    ]
    proposal = plan(cards, *team)
    assert [order_of(proposal, c)[0] for c in ("C01", "C03", "C05")] == [11, 21, 31]


def test_file_order_decides_between_urgency_and_due_date() -> None:
    swapped = parse_rules(
        DEFAULT_RULES.replace("Commande urgente d'abord", "Échéance la plus proche d'abord")
        .replace("2. Puis échéance la plus proche", "2. Puis commande urgente")
    )  # fmt: skip
    cards = [card(1, due_date=date(2027, 1, 13)), card(2, urgent=True)]
    assert order_of(plan(cards)) == [2, 1]
    assert order_of(plan(cards, rules=swapped)) == [1, 2]


def test_impossible_delay_alerts_without_changing_the_order() -> None:
    late = card(1, due_date=date(2027, 1, 11), estimated_minutes=2000)
    proposal = plan([late, card(2, urgent=True)])
    assert order_of(proposal) == [2, 1]
    assert len(proposal.alerts) == 1 and "Ordre n° 1" in proposal.alerts[0]


def test_delay_counts_the_work_that_follows_the_cut() -> None:
    due = date(2027, 1, 11)
    cut = cutting(1, due_date=due, next=[NextStep(operation="ASM", minutes=2000)])
    assert len(plan([cut]).alerts) == 1
    assert plan([cutting(1, due_date=due)]).alerts == []
    # Partagé entre deux ouvrières, le même travail tient dans la journée.
    shared = cutting(1, due_date=due, next=[NextStep(operation="ASM", minutes=1800)])
    assert plan([shared], worker(), worker("C02")).alerts == []


# Critère facultatif « même ouvrière » (ADR 0041) ------------------------------------------
SAME = replace(RULES, same_worker=True)


def test_next_step_stays_with_the_same_worker_only_when_the_rule_is_written() -> None:
    cards = [card(1, order_id=1), card(2, order_id=1, operation="FIN", step=2)]
    team = [worker(operations=["ASM", "FIN"]), worker("C02", operations=["FIN"])]
    assert order_of(plan(cards, *team), "C02") == [2]
    assert order_of(plan(cards, *team, rules=SAME), "C01") == [1, 2]


def test_finished_step_counts_too() -> None:
    cards = [
        card(1, urgent=True, operation="FIN"),
        card(2, operation="FIN", step=2, previous_worker="C01"),
    ]
    team = [worker(operations=["FIN"]), worker("C02", operations=["FIN"])]
    assert order_of(plan(cards, *team), "C02") == [2]
    assert order_of(plan(cards, *team, rules=SAME), "C01") == [1, 2]


@pytest.mark.parametrize("change", [{"present": False}, {"operations": ["ASM"]}])
def test_absent_or_unskilled_worker_does_not_keep_the_batch(change: dict[str, Any]) -> None:
    cards = [card(2, operation="FIN", step=2, previous_worker="C01")]
    team = [worker(**({"operations": ["FIN"]} | change)), worker("C02", operations=["FIN"])]
    assert order_of(plan(cards, *team, rules=SAME), "C02") == [2]


def test_threatened_due_date_goes_to_who_finishes_first() -> None:
    today = AT.date()
    cards = [
        card(1, urgent=True, operation="FIN", estimated_minutes=1000),
        card(2, operation="FIN", step=2, previous_worker="C01", due_date=today),
    ]
    team = [worker(operations=["FIN"]), worker("C02", operations=["FIN"])]
    assert order_of(plan(cards, *team, rules=SAME), "C02") == [2]


# Règles du fichier ------------------------------------------------------------------------
def test_rules_of_the_repository_are_understood() -> None:
    assert RULES.ranking == (Criterion.URGENT, Criterion.DUE_DATE)


def test_same_worker_is_known_but_not_in_service() -> None:
    assert not RULES.same_worker


@pytest.mark.parametrize("ranking", [RULES.ranking, RULES.ranking[::-1]])
@pytest.mark.parametrize("same_worker", [False, True])
def test_rules_written_by_the_code_are_read_back(
    ranking: tuple[Criterion, ...], same_worker: bool
) -> None:
    rules = Rules(ranking=ranking, same_worker=same_worker)
    assert parse_rules(render_rules(rules)) == rules


def test_code_writes_the_file_of_the_repository() -> None:
    assert render_rules(RULES) == DEFAULT_RULES


def test_numbers_case_accents_and_spaces_do_not_matter() -> None:
    text = DEFAULT_RULES.replace("1. Commande", "  1)  COMMANDE").replace("échéance", "echeance")
    assert parse_rules(text) == RULES


@pytest.mark.parametrize(
    ("text", "field"),
    [
        (DEFAULT_RULES + "\n6. Les robes avant les pantalons.", "unknown"),
        (DEFAULT_RULES + "\n6. Commande urgente d'abord.", "duplicated"),
        ("\n".join(DEFAULT_RULES.splitlines()[1:]), "missing"),
        ("", "missing"),
    ],
)
def test_rules_the_code_cannot_follow_are_refused(text: str, field: str) -> None:
    with pytest.raises(RulesError) as err:
        parse_rules(text)
    assert getattr(err.value, field)


def lot_before(card: CardView, cards: list[CardView]) -> bool:
    """Une étape précédente du même lot est encore à finir."""
    lot = (card.order_id, card.variant, card.batch_number)
    return any(
        c.kind == "batch"
        and (c.order_id, c.variant, c.batch_number) == lot
        and (c.step or 0) < (card.step or 0)
        for c in cards
    )


# Ateliers tirés au hasard ---------------------------------------------------------------------
OPERATIONS = ["ASM", "BRODE", "FIN"]


def random_workshop(rng: random.Random) -> Snapshot:
    workers: list[dict[str, Any]] = [
        {
            "code": f"C{i:02}",
            "present": rng.random() < 0.8,
            "operations": [o for o in OPERATIONS if rng.random() < 0.5],
            "can_cut": rng.random() < 0.3,
            "current_card_id": None,
        }
        for i in range(rng.randint(1, 12))
    ]
    cards: list[CardView] = []
    for order_id in range(1, rng.randint(2, 9)):
        order: dict[str, Any] = {
            "order_id": order_id,
            "urgent": rng.random() < 0.25,
            "due_date": AT.date() + timedelta(days=rng.randint(0, 14)),
        }
        if rng.random() < 0.4:
            cards.append(cutting(len(cards) + 1, **order))
            continue
        for variant in ("M", "L"):
            for batch in range(1, rng.randint(2, 4)):
                first = rng.randint(1, 3)
                for step in range(first, 4):
                    extra: dict[str, Any] = {}
                    operation, card_id = OPERATIONS[step - 1], len(cards) + 1
                    free = [
                        w
                        for w in workers
                        if operation in w["operations"] and w["current_card_id"] is None
                    ]
                    if step == first and free and rng.random() < 0.3:
                        holder = rng.choice(free)
                        if holder["present"] and rng.random() < 0.5:
                            holder["current_card_id"] = card_id
                            extra = {"status": "in_progress"}
                        else:
                            extra = {"status": "paused", "held_by": holder["code"]}
                    if rng.random() < 0.05:
                        extra["blocked"] = "machine"
                    extra |= {"variant": variant, "batch_number": batch, "step": step}
                    cards.append(card(card_id, operation=operation, **order, **extra))
    return Snapshot.model_validate({"at": AT, "workers": workers, "cards": cards})


@pytest.mark.parametrize("rules", [RULES, SAME], ids=["en service", "même ouvrière"])
def test_random_workshops_are_never_refused_and_ready_urgent_work_never_waits(rules: Rules) -> None:
    rng = random.Random(20270115)
    for _ in range(1000):
        snapshot = random_workshop(rng)
        proposal = build_plan(snapshot, rules)
        assert verify(snapshot, proposal) == [], snapshot
        assert build_plan(snapshot, rules) == proposal
        cards = {c.id: c for c in snapshot.cards}
        for w in snapshot.workers:
            queue = [cards[i] for i in order_of(proposal, w.code)]
            own = [c for c in queue if c.id != w.current_card_id and c.held_by != w.code]
            # Une étape urgente peut passer après un lot ordinaire si elle attend la précédente.
            ready = [c for c in own if not (c.kind == "batch" and lot_before(c, snapshot.cards))]
            for urgent in ready:
                if urgent.urgent:
                    before = own[: own.index(urgent)]
                    assert all(c.urgent for c in before), snapshot


# Demandes faites en refusant un plan (ADR 0048) ----------------------------------------------
def test_asked_order_comes_before_an_urgent_one_but_not_before_started_work() -> None:
    cards = [card(1, status="in_progress"), card(2, urgent=True), card(3)]
    me = worker(current_card_id=1)
    assert order_of(plan(cards, me)) == [1, 2, 3]
    assert order_of(plan(cards, me, wishes=Wishes(first_orders=[3]))) == [1, 3, 2]


def test_spared_worker_keeps_only_what_nobody_else_can_do() -> None:
    cards = [card(1), card(2), card(3, operation="FIN")]
    workers = [worker("C01", operations=["ASM", "FIN"]), worker("C02")]
    wishes = Wishes(spared_workers=["C01"])
    assert order_of(plan(cards, *workers, wishes=wishes), "C01") == [3]
    assert order_of(plan(cards, *workers, wishes=wishes), "C02") == [1, 2]


def test_same_worker_can_be_asked_for_one_plan_without_the_rule() -> None:
    cards = [
        card(1, order_id=1, estimated_minutes=60),
        card(2, order_id=1, step=2, operation="FIN", estimated_minutes=30),
    ]
    workers = [worker(c, operations=["ASM", "FIN"]) for c in ("C01", "C02")]
    assert RULES.same_worker is False
    assert order_of(plan(cards, *workers)) == [1]
    assert order_of(plan(cards, *workers, wishes=Wishes(same_worker=True))) == [1, 2]


def test_a_second_refusal_keeps_the_first_wish() -> None:
    first = Wishes(first_orders=[1], spared_workers=["C01"])
    both = first.then(Wishes(first_orders=[2], same_worker=True))
    assert both == Wishes(first_orders=[2, 1], spared_workers=["C01"], same_worker=True)
