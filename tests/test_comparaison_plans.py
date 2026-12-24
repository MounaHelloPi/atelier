"""Cas de planification : mêmes situations et même note pour l'agent et le code."""

import json
from pathlib import Path

import pytest

from atelier.planning.schemas import CODE_ONLY, PlanProposal
from tests.fake_anthropic import FakeClient, Response, connection_error, tool_use
from tools.comparaison.plans import (
    AGENT_UNCHANGED,
    SITUATIONS,
    agent_hash,
    by_code,
    grade_try,
    main,
    planning_cases,
)
from tools.eval.cases import Case

SMALL, FULL = planning_cases()
# Changer une règle de l'atelier reste libre : l'outil, lui, refuse alors de partir.
pytestmark = pytest.mark.skipif(
    agent_hash() != AGENT_UNCHANGED, reason="la consigne de planification a changé"
)


def test_the_situations_hold_nothing_the_agent_would_not_see() -> None:
    assert (len(SMALL), len(FULL)) == (9, 4)
    for data in json.loads(SITUATIONS.read_text(encoding="utf-8")):
        assert all(not CODE_ONLY & set(card) for card in data["situation"]["cards"])


@pytest.mark.parametrize("case", SMALL, ids=lambda c: c.id)
def test_the_written_answers_pass(case: Case) -> None:
    """La note ajoutée ici ne refuse aucune bonne réponse écrite à la main."""
    assert grade_try(case, PlanProposal.model_validate(case.reference))[0] == []


@pytest.mark.parametrize("case", SMALL + FULL, ids=lambda c: c.id)
def test_the_code_passes_every_case(case: Case) -> None:
    assert case.situation is not None
    assert grade_try(case, by_code(case.situation))[0] == []


def test_a_bad_plan_of_the_whole_workshop_fails() -> None:
    case = FULL[0]
    assert case.situation is not None
    plan = by_code(case.situation)
    missing = plan.model_copy(update={"assignments": plan.assignments[1:]})
    assert grade_try(case, missing)[0]
    # Une file à l'envers : l'urgent passe après le reste.
    size = len(plan.assignments)
    turned = [a.model_copy(update={"position": size - a.position}) for a in plan.assignments]
    assert grade_try(case, plan.model_copy(update={"assignments": turned}))[0]


def test_dry_run_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--a-blanc", "--essais", "2", "--sortie", str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert "ESSAI À BLANC" in text
    assert "26/26 |" in text
    assert not list(tmp_path.iterdir())


def test_an_outage_keeps_what_is_already_paid(tmp_path: Path) -> None:
    good = Response(content=[tool_use("submit_plan", SMALL[0].reference)])
    client = FakeClient(good, connection_error())
    args = ["--sortie", str(tmp_path), "--nom", "essai"]
    assert main(args, client_factory=lambda: client) == 1
    text = (tmp_path / "essai.md").read_text(encoding="utf-8")
    assert "Incomplet" in text
    report = json.loads((tmp_path / "essai.json").read_text(encoding="utf-8"))
    assert [(t["mode"], t["problems"]) for t in report["tries"]] == [
        ("ancienne", []),
        ("nouvelle", []),
    ]


def test_the_budget_stops_the_run(tmp_path: Path) -> None:
    good = Response(content=[tool_use("submit_plan", SMALL[0].reference)])
    client = FakeClient(good)
    args = ["--plafond", "0.000001", "--sortie", str(tmp_path), "--nom", "essai"]
    assert main(args, client_factory=lambda: client) == 1
    assert "plafond" in (tmp_path / "essai.md").read_text(encoding="utf-8")


def test_no_key_costs_nothing(tmp_path: Path) -> None:
    def no_key() -> FakeClient:
        raise RuntimeError("absente")

    assert main(["--sortie", str(tmp_path)], client_factory=no_key) == 2
    assert not list(tmp_path.iterdir())
