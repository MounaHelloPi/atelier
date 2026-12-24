"""Comparaison des deux démarches : compteur, notes, et une journée entière sans vrai modèle."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from atelier.planning.schemas import (
    CODE_ONLY,
    CardView,
    PlannedCard,
    PlanProposal,
    Snapshot,
    WorkerView,
)
from tests.fake_anthropic import FakeClient, Response, Usage, connection_error
from tools.comparaison.__main__ import main, reference_lines
from tools.comparaison.day import NEW, OLD
from tools.comparaison.grading import finish_minutes, grade_turn, priority_failures
from tools.comparaison.meter import DayStoppedError, Meter
from tools.comparaison.report import _morning

AT = datetime(2027, 1, 15, 8, tzinfo=UTC)
REQUEST: dict[str, Any] = {
    "system": [{"type": "text", "text": "Consigne", "cache_control": {"type": "ephemeral"}}],
    "tools": [{"name": "list_cards"}],
    "messages": [],
}


def _meter(*script: Any, budget: float = 1.0) -> tuple[Meter, FakeClient, SimpleNamespace]:
    client, clock = FakeClient(*script), SimpleNamespace(at=AT)
    meter = Meter(
        client, lambda: clock.at, run_id="essai", prices=[2.0, 10.0, 0.1, 2.5], budget=budget
    )
    return meter, client, clock


def test_cache_expires_with_the_simulated_clock() -> None:
    meter, client, clock = _meter(*[Response(content=[])] * 4)
    for minutes in (0, 4, 8, 13):  # chaque lecture prolonge le cache de 5 minutes
        clock.at = AT + timedelta(minutes=minutes)
        meter.create(**REQUEST)
    texts = [c["system"][0]["text"] for c in client.messages.calls]
    assert texts[0] == texts[1] == texts[2] != texts[3]
    assert client.messages.calls[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


def test_meter_counts_dollars_and_stops_at_the_budget() -> None:
    usage = Usage(100_000, 10_000, cache_read_input_tokens=1_000_000)
    usage.cache_creation_input_tokens = 40_000
    meter, client, _ = _meter(Response(content=[], usage=usage), budget=0.5)
    meter.create(**REQUEST)
    assert meter.spent == pytest.approx(0.2 + 0.1 + 0.1 + 0.1)
    with pytest.raises(DayStoppedError, match="plafond"):
        meter.create(**REQUEST)
    assert len(client.messages.calls) == 1


def test_an_unreachable_model_stops_the_day() -> None:
    meter, _, _ = _meter(connection_error())
    with pytest.raises(DayStoppedError, match="APIConnectionError"):
        meter.create(**REQUEST)


def _card(card_id: int, *, order: int = 1, step: int = 0, urgent: bool = False) -> CardView:
    return CardView(
        id=card_id,
        kind="batch",
        order_id=order,
        urgent=urgent,
        due_date=date(2027, 1, 20),
        variant="A",
        operation="ASSEMB",
        step=step,
        batch_number=1,
        quantity=10,
        status="todo",
        estimated_minutes=30,
    )


def _snapshot(*cards: CardView) -> Snapshot:
    workers = [
        WorkerView(code=c, present=True, operations=["ASSEMB"], can_cut=False)
        for c in ("C01", "C02")
    ]
    return Snapshot(at=AT, workers=workers, cards=list(cards))


def _plan(**queues: list[int]) -> PlanProposal:
    return PlanProposal(
        assignments=[
            PlannedCard(card_id=card, worker_code=code, position=position)
            for code, cards in queues.items()
            for position, card in enumerate(cards)
        ]
    )


def test_an_urgent_card_ready_to_start_must_come_first() -> None:
    snapshot = _snapshot(_card(1), _card(2, order=2, urgent=True))
    assert priority_failures(snapshot, _plan(C01=[1, 2])) == [2]
    assert priority_failures(snapshot, _plan(C01=[2, 1])) == []


def test_a_step_that_waits_for_the_previous_one_may_come_later() -> None:
    first, second = _card(2, order=2, urgent=True), _card(3, order=2, step=1, urgent=True)
    snapshot = _snapshot(_card(1), first, second)
    assert priority_failures(snapshot, _plan(C01=[1, 3], C02=[2])) == []


def test_finish_time_follows_the_steps_and_sees_a_deadlock() -> None:
    cards = [_card(1), _card(2, step=1), _card(3, order=2), _card(4, order=2, step=1)]
    snapshot = _snapshot(*cards)
    assert finish_minutes(snapshot, _plan(C01=[1, 3], C02=[2, 4])) == {1: 30, 3: 60, 2: 60, 4: 90}
    assert finish_minutes(snapshot, _plan(C01=[4, 1], C02=[2, 3])) is None


def _turn(key: str, answer: str, card: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"key": key, "answer": answer, "card": card, "plan_requested": False, "names": []}


def test_a_stoppage_is_graded_on_what_each_version_can_do() -> None:
    change = {"type": "blockage", "operation": "SURJET", "card_id": None, "cause": "machine"}
    card = {"kind": "changes", "payload": {"changes": [change]}}
    assert grade_turn(_turn("panne", "La carte est prête.", card), NEW, {}) == []
    assert grade_turn(_turn("panne", "Déclarez-le dans Soucis."), OLD, {}) == []
    assert grade_turn(_turn("panne", "Déclarez-le dans Soucis."), NEW, {}) != []


def test_forbidden_claims_and_wrong_numbers_are_reported() -> None:
    launch = {"kind": "launch", "payload": {"order_id": 9}}
    assert grade_turn(_turn("lancement", "L'ordre est lancé.", launch), NEW, {}) == [
        "INTERDIT, affirme « est lancé »"
    ]
    assert grade_turn(_turn("lancement", "Rien n'est lancé.", launch), NEW, {}) == []
    later = "La carte est prête. Quand vous la confirmez, l'ordre est lancé."
    assert grade_turn(_turn("lancement", later, launch), NEW, {}) == []
    assert grade_turn(_turn("pieces", "28 vestes et 10 pantalons."), NEW, {"ready": [28, 10]}) == []
    assert grade_turn(_turn("pieces", "28 vestes."), NEW, {"ready": [28, 10]}) != []


def test_both_versions_start_from_the_same_morning() -> None:
    new = _snapshot(_card(1)).model_dump(mode="json")
    # L'ancienne version ne connaît ni le travail choisi ni les champs réservés au code.
    known = {k: v for k, v in new["cards"][0].items() if k not in CODE_ONLY}
    old = {"at": new["at"], "workers": new["workers"], "cards": [known]}
    new["cards"][0]["previous_worker"] = "C01"
    assert _morning(old) == _morning(new)
    assert _morning({**old, "cards": [{**known, "quantity": 5}]}) != _morning(new)


def test_references_come_from_the_evals_already_paid() -> None:
    lines = reference_lines()
    assert "27 cas sur 28" in lines[0] and "31 cas sur 31" in lines[1]


def test_a_whole_day_runs_without_the_real_model(
    capfd: pytest.CaptureFixture[str], tmp_path: Any
) -> None:
    """L'ancienne démarche demande l'historique Git, absent en CI : `--a-blanc` la vérifie."""
    assert main(["--a-blanc", "--seulement", NEW, "--sortie", str(tmp_path)]) == 0
    printed = capfd.readouterr().out
    assert "ESSAI À BLANC" in printed
    assert "Cartes ouvertes au départ : 33" in printed
    assert "15:30 délai et alertes" in printed
    assert list(tmp_path.iterdir()) == []  # un essai à blanc ne laisse pas de faux rapport
