"""Boucle complète (ADR 0036) : proposition, rejeu, eval, adoption. Aucun appel au modèle."""

import json
import shutil
from pathlib import Path

import pytest

from atelier.config import load_settings
from tests.test_plan_service import cards  # noqa: F401  (fixture)
from tests.test_rule_proposal import (  # noqa: F401  (fixtures)
    NEW_RULES,
    _proposal,
    changed,
    db_url,
    session,
)
from tools.apprentissage import adoption
from tools.apprentissage.__main__ import main
from tools.eval.cases import CASES_DIR, load_cases
from tools.eval.runner import CaseResult, Report, Run, prompts_hash


def _never() -> None:
    raise AssertionError("aucun appel au modèle attendu")


@pytest.fixture
def proposed(changed: None, tmp_path: Path) -> Path:  # noqa: F811
    answer = tmp_path / "reponse.json"
    answer.write_text(_proposal().model_dump_json(), encoding="utf-8")
    out = tmp_path / "sortie"
    args = ["proposer", "--min-ecarts", "1", "--sortie", str(out), "--reponse", str(answer)]
    assert main(args, client_factory=_never) == 0  # type: ignore[arg-type]
    (week,) = out.iterdir()
    return week


def _report(tmp_path: Path, **changes: object) -> Path:
    ids = [(c.id, c.rule) for c in load_cases()] + [("finition-par-qui-a-assemble", "r")]
    data = {
        "model": load_settings().agent_model,
        "prompts_hash": prompts_hash(NEW_RULES),
        "cases_hash": "essai",
        "rules": NEW_RULES,
        "cases": [CaseResult(id=i, rule=r, runs=[Run()]) for i, r in ids],
        **changes,
    }
    path = tmp_path / "eval.json"
    path.write_text(Report.model_validate(data).model_dump_json(), encoding="utf-8")
    return path


def test_recorded_answer_is_checked_and_traced_like_a_call(proposed: Path) -> None:
    trace = json.loads((proposed / "trace.json").read_text(encoding="utf-8"))
    assert trace["model"] == "réponse enregistrée (reponse.json)"
    assert trace["transcript"] == [] and trace["refusals"] == []
    assert (proposed / "regles.txt").read_text(encoding="utf-8").strip() == NEW_RULES


def test_a_trace_can_be_replayed(proposed: Path, tmp_path: Path) -> None:
    again = tmp_path / "rejeu"
    args = ["proposer", "--min-ecarts", "1", "--sortie", str(again)]
    args += ["--reponse", str(proposed / "trace.json")]
    assert main(args, client_factory=_never) == 0  # type: ignore[arg-type]
    (week,) = again.iterdir()
    assert (week / "cas.yaml").read_text() == (proposed / "cas.yaml").read_text()


def test_accepted_eval_prepares_the_pr_files(proposed: Path, tmp_path: Path) -> None:
    rules_file = tmp_path / "regles.txt"
    cases_dir = tmp_path / "cas"
    shutil.copytree(CASES_DIR, cases_dir)
    result = adoption.adopt(
        proposed,
        _report(tmp_path),
        model=load_settings().agent_model,
        rules_file=rules_file,
        cases_dir=cases_dir,
    )
    assert result.refusals == []
    assert rules_file.read_text(encoding="utf-8").strip() == NEW_RULES
    assert (cases_dir / "29-finition-par-qui-a-assemble.yaml").is_file()
    assert "verdict accepté" in (proposed / "adoption.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("changes", "refusal"),
    [
        (
            {"cases": [CaseResult(id="x", rule="r", runs=[Run(failures=["raté"])])]},
            "eval_not_accepted",
        ),
        ({"model": "simulé"}, "eval_other_model"),
        ({"rules": None}, "eval_other_rules"),
        ({"prompts_hash": "000000000000"}, "eval_stale"),
        ({"cases": [CaseResult(id="urgent-d-abord", rule="r", runs=[Run()])]}, "eval_without_case"),
        (
            {"cases": [CaseResult(id="finition-par-qui-a-assemble", rule="r", runs=[Run()])]},
            "eval_incomplete",
        ),
    ],
)
def test_adoption_refused_without_a_real_accepted_eval(
    proposed: Path, tmp_path: Path, changes: dict[str, object], refusal: str
) -> None:
    rules_file = tmp_path / "regles.txt"
    result = adoption.adopt(
        proposed,
        _report(tmp_path, **changes),
        model=load_settings().agent_model,
        rules_file=rules_file,
        cases_dir=tmp_path,
    )
    assert refusal in result.refusals
    assert not rules_file.exists() and not (proposed / "adoption.md").exists()


def test_adopt_command_refuses_a_simulated_eval(
    proposed: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = (Path(adoption.RULES_FILE)).read_text(encoding="utf-8")
    report = _report(tmp_path, model="simulé")
    assert main(["adopter", str(proposed), "--eval", str(report)]) == 1
    assert "eval_other_model" in capsys.readouterr().out
    assert Path(adoption.RULES_FILE).read_text(encoding="utf-8") == before
