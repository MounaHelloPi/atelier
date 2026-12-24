"""L'agent propose une règle et un cas d'eval tirés des écarts (ADR 0036). Faux client seul."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from atelier.db import create_all, make_engine, make_session_factory
from atelier.models import utcnow
from atelier.planning.learning import ChangeKind, Example, pseudonymize, weekly_report
from atelier.planning.planner import build_plan
from atelier.planning.rules import Criterion, parse_rules, render_rules, rules_from_criteria
from atelier.planning.schemas import PlanProposal, Snapshot
from atelier.planning.service import DEFAULT_RULES, change_assignment, propose_plan
from tests.database import database_url
from tests.fake_anthropic import FakeClient, Response, tool_use
from tests.test_plan_service import KW, NOW, _good, cards  # noqa: F401  (fixture)
from tools.apprentissage import proposal
from tools.apprentissage.__main__ import main
from tools.eval.__main__ import main as eval_main
from tools.eval.cases import load_case, load_cases
from tools.eval.grading import grade

CRITERIA = ["urgent", "due_date", "same_worker", "least_busy", "fastest", "delay_alert"]
NEW_RULES = render_rules(rules_from_criteria(CRITERIA))
CODES, NAMES = {"A1", "B2", "C3"}, {"Prénomun", "Prénomdeux", "Prénomsecret"}


def _card(card_id: int, operation: str, step: int) -> dict[str, Any]:
    return {
        "id": card_id,
        "kind": "batch",
        "order_id": 11,
        "urgent": False,
        "due_date": "2027-01-20",
        "variant": "HOOD-MOL-BLEU-48",
        "operation": operation,
        "step": step,
        "batch_number": 1,
        "quantity": 10,
        "status": "todo",
        "estimated_minutes": 60,
    }


def _case(**changes: Any) -> dict[str, Any]:
    case = {
        "id": "finition-par-qui-a-assemble",
        "kind": "plan",
        "rule": "La finition d'un lot va de préférence à qui l'a assemblé",
        "situation": {
            "at": "2027-01-11T07:00:00",
            "workers": [
                {
                    "code": "C01",
                    "present": True,
                    "operations": ["ASSEMB", "FINIT"],
                    "can_cut": False,
                },
                {"code": "C02", "present": True, "operations": ["FINIT"], "can_cut": False},
            ],
            "cards": [_card(1, "ASSEMB", 1), _card(2, "FINIT", 2)],
        },
        "expected": {"assigned": {2: "C01"}},
    }
    return {**case, **changes}


def _proposal(**changes: Any) -> proposal.RuleProposal:
    data = {
        "rule_found": True,
        "criteria": CRITERIA,
        "explanation": "La finition a été rendue trois fois à l'ouvrière de l'assemblage.",
        "case": _case(),
    }
    return proposal.RuleProposal.model_validate({**data, **changes})


def _example(**changes: Any) -> Example:
    """La propriétaire rend la finition à l'ouvrière de l'assemblage."""
    case = _case()
    situation = Snapshot.model_validate(case["situation"])
    proposed = build_plan(situation, parse_rules(DEFAULT_RULES))
    changed = build_plan(situation, parse_rules(NEW_RULES))
    data = {
        "kind": ChangeKind.OTHER_WORKER,
        "card_id": 2,
        "reason": None,
        "situation": situation,
        "proposed": proposed,
        "changed": changed,
    }
    return Example(**{**data, **changes})


def _outcome(p: proposal.RuleProposal, *examples: Example) -> proposal.Outcome:
    return proposal.check(
        p,
        current_rules=DEFAULT_RULES,
        worker_codes=CODES,
        first_names=NAMES,
        known_cases=load_cases(),
        examples=list(examples) or [_example()],
    )


# Exemples anonymisés --------------------------------------------------------------------
def test_pseudonyms_replace_codes_everywhere_and_nothing_else() -> None:
    snap = Snapshot.model_validate(
        {
            "at": "2027-01-11T07:00:00",
            "workers": [
                {"code": "B2", "present": True, "operations": [], "can_cut": True},
                {"code": "A1", "present": False, "operations": [], "can_cut": True},
            ],
            "cards": [{**_card(1, "A1B", 1), "status": "paused", "held_by": "A1"}],
        }
    )
    plan = PlanProposal.model_validate(
        {
            "assignments": [{"card_id": 1, "worker_code": "B2", "position": 0}],
            "alerts": ["A1 absente, carte reprise par B2"],
        }
    )
    situation, (renamed,) = pseudonymize(snap, plan)
    assert [w.code for w in situation.workers] == ["OUV01", "OUV02"]
    assert situation.cards[0].held_by == "OUV02" and situation.cards[0].operation == "A1B"
    assert renamed.assignments[0].worker_code == "OUV01"
    assert renamed.alerts == ["OUV02 absente, carte reprise par OUV01"]


def test_report_keeps_anonymous_examples(session: Session, cards: dict[str, int]) -> None:  # noqa: F811
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    change_assignment(
        session, plan, cards["FIN"], "A1", 1, at=NOW, min_batches=5, actor="o", reason="suite"
    )
    today = utcnow().date()
    (example,) = weekly_report(
        session, today.fromordinal(today.toordinal() - today.weekday())
    ).examples
    assert example.kind is ChangeKind.OTHER_WORKER and example.reason == "suite"
    sent = json.dumps(
        [example.situation.model_dump(mode="json"), example.changed.model_dump(mode="json")]
    )
    for secret in (*CODES, "Prénom"):
        assert f'"{secret}"' not in sent and secret not in sent.replace("ASM", "")


def test_examples_with_a_reason_come_first() -> None:
    from atelier.planning.learning import WeekReport

    empty = Snapshot.model_validate({"at": "2027-01-11T07:00:00", "workers": [], "cards": []})
    plan = PlanProposal(assignments=[])

    def ex(n: int, reason: str | None) -> Example:
        return Example(ChangeKind.NEW_RANK, n, reason, empty, plan, plan)

    report = WeekReport(start=utcnow().date())
    report.examples = [ex(1, None), ex(2, "motif"), ex(3, None), ex(4, None)]
    assert [e.card_id for e in proposal.select_examples(report, per_kind=2)] == [2, 4]


# Vérifications du code -------------------------------------------------------------------
def test_good_proposal_passes_and_the_code_writes_rules_and_reference() -> None:
    outcome = _outcome(_proposal())
    assert outcome.refusals == [] and outcome.accepted
    assert outcome.rules == NEW_RULES and parse_rules(outcome.rules).same_worker
    assert (outcome.followed, outcome.total) == ((0, 1), 1)
    assert outcome.case is not None
    assert [a["worker_code"] for a in outcome.case.reference["assignments"]] == ["C01", "C01"]


@pytest.mark.parametrize(
    ("changes", "refusal"),
    [
        ({"criteria": [*CRITERIA, "robes_first"]}, "rule_unknown"),
        ({"criteria": [*CRITERIA, "La finition à qui a assemblé."]}, "rule_unknown"),
        ({"criteria": [*CRITERIA, "urgent"]}, "rule_duplicated"),
        ({"criteria": CRITERIA[1:]}, "rule_missing"),
        ({"criteria": []}, "rule_missing"),
        # Même sens, autre place : pas une nouvelle règle.
        ({"criteria": ["urgent", "due_date", "delay_alert", "fastest", "least_busy"]},
         "rules_unchanged"),
        # L'échéance avant l'urgence casse un cas de la propriétaire.
        ({"criteria": ["due_date", "urgent", *CRITERIA[2:]]}, "breaks_case:urgent-d-abord"),
        ({"explanation": "Prénomdeux préfère la finition."}, "names_worker"),
        ({"explanation": "Pas de couture pour a1."}, "names_worker"),
        ({"case": None}, "case_missing"),
        ({"case": _case(kind="tricot")}, "case_invalid"),
        ({"case": _case(id="urgent-d-abord")}, "case_duplicate"),
        ({"case": _case(expected={})}, "case_checks_nothing"),
        ({"case": _case(rule="Comme Prénomun")}, "case_names_worker"),
        ({"case": _case(expected={"assigned": {2: "C02"}})}, "case_fails"),
        ({"case": _case(expected={"assigned": {1: "C01"}})}, "case_already_passes"),
    ],
)  # fmt: skip
def test_each_check_refuses(changes: dict[str, Any], refusal: str) -> None:
    assert refusal in _outcome(_proposal(**changes)).refusals


def test_rule_that_follows_no_change_of_the_week_is_refused() -> None:
    kept = _example(changed=_example().proposed)
    assert _outcome(_proposal(), kept).refusals == ["follows_no_change"]


def test_agent_can_only_choose_criteria_the_planner_knows() -> None:
    schema = proposal.TOOLS[0]["input_schema"]["properties"]
    assert schema["criteria"]["items"]["enum"] == [c.value for c in Criterion]
    assert "rules" not in schema
    assert all(f"- {c.value}" in proposal.SYSTEM for c in Criterion)


# Appel à l'agent (faux client) et fichiers --------------------------------------------
def _answer(p: proposal.RuleProposal) -> Response:
    return Response(content=[tool_use(proposal.SUBMIT, p.model_dump(mode="json"))])


@pytest.fixture
def db_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = database_url(tmp_path / "atelier.db")
    monkeypatch.setenv("DATABASE_URL", url)
    return url


@pytest.fixture
def session(db_url: str) -> Iterator[Session]:
    """Base dans un fichier : la commande la relit."""
    engine = make_engine(db_url)
    create_all(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


@pytest.fixture
def changed(session: Session, cards: dict[str, int]) -> None:  # noqa: F811
    plan = propose_plan(session, FakeClient(_good(cards)), at=NOW, **KW).plan
    assert plan is not None
    change_assignment(
        session, plan, cards["FIN"], "A1", 1, at=NOW, min_batches=5, actor="o", reason="suite"
    )
    session.commit()


def _never() -> FakeClient:
    raise AssertionError("aucun appel au modèle attendu")


def test_too_few_changes_means_no_call(changed: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["proposer"], client_factory=_never) == 0
    assert "aucun appel" in capsys.readouterr().out


def test_dry_run_shows_anonymous_examples(
    changed: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["proposer", "--a-blanc", "--min-ecarts", "1"], client_factory=_never) == 0
    out = capsys.readouterr().out
    assert "Exemple 1" in out and '"OUV01"' in out and "suite" in out
    for secret in ('"A1"', '"B2"', '"C3"', "Prénom"):
        assert secret not in out


def test_accepted_proposal_is_written_for_a_pr(
    changed: None, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeClient(_answer(_proposal()))
    out_dir = tmp_path / "apprentissage"
    args = ["proposer", "--min-ecarts", "1", "--sortie", str(out_dir)]
    assert main(args, client_factory=lambda: client) == 0
    (week,) = out_dir.iterdir()
    names = {p.name for p in week.iterdir()}
    assert names == {"rapport.md", "trace.json", "regles.txt", "cas.yaml", "proposition.md"}
    assert (week / "regles.txt").read_text(encoding="utf-8").strip() == NEW_RULES
    case = load_case(week / "cas.yaml")
    assert grade(case, case.parse(case.reference)).failures == []
    note = (week / "proposition.md").read_text(encoding="utf-8")
    assert "+3. L'étape suivante d'un lot" in note and "0 sur 1" in note and "--cas-en-plus" in note
    trace = json.loads((week / "trace.json").read_text(encoding="utf-8"))
    assert trace["refusals"] == [] and trace["transcript"]
    sent = client.messages.sent_text()
    assert "Exemple 1" in sent and '"A1"' not in sent and "Prénom" not in sent
    assert len(client.messages.calls) == 1

    # L'eval prend le cas proposé en plus des siens, sans appel (--a-blanc).
    assert eval_main(["--a-blanc", "--cas-en-plus", str(week / "cas.yaml")]) == 0
    assert "32 cas valides" in capsys.readouterr().out


def test_refused_proposal_writes_only_the_trace(changed: None, tmp_path: Path) -> None:
    client = FakeClient(_answer(_proposal(criteria=[*CRITERIA, "robes_first"])))
    args = ["proposer", "--min-ecarts", "1", "--sortie", str(tmp_path / "sortie")]
    assert main(args, client_factory=lambda: client) == 1
    (week,) = (tmp_path / "sortie").iterdir()
    assert {p.name for p in week.iterdir()} == {"rapport.md", "trace.json"}
    trace = json.loads((week / "trace.json").read_text(encoding="utf-8"))
    assert trace["refusals"] == ["rule_unknown"]


def test_no_rule_found_writes_no_rule(changed: None, tmp_path: Path) -> None:
    answer = proposal.RuleProposal(rule_found=False, explanation="Un seul écart, pas d'habitude.")
    args = ["proposer", "--min-ecarts", "1", "--sortie", str(tmp_path / "sortie")]
    assert main(args, client_factory=lambda: FakeClient(_answer(answer))) == 0
    (week,) = (tmp_path / "sortie").iterdir()
    assert not (week / "regles.txt").exists()


def test_report_command_still_works(changed: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "Carte donnée à une autre ouvrière" in capsys.readouterr().out
