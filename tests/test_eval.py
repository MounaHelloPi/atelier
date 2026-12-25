"""Script d'eval (tâche 3.1) : cas, notation, verdict et rapport, sans appel au vrai modèle."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from atelier.models import ChatCardKind
from atelier.planning.schemas import PlanProposal
from atelier.pricing import cost
from tests.fake_anthropic import (
    FakeClient,
    Response,
    Usage,
    connection_error,
    credit_error,
    submit,
    system_text,
    tool_use,
)
from tools.eval.__main__ import main
from tools.eval.cases import CASES_DIR, Case, load_cases
from tools.eval.grading import grade
from tools.eval.progress import ConsoleProgress
from tools.eval.report import compare_lines, render
from tools.eval.runner import Report, run_eval

CASES = load_cases()
BY_ID = {c.id: c for c in CASES}


def answer(case: Case) -> Response:
    name = "submit_plan" if case.kind == "plan" else "submit_incident"
    return Response(content=[tool_use(name, case.reference)])


def run(case_id: str, *script: Response | Exception, max_steps: int = 1) -> Report:
    return run_eval(
        FakeClient(*script), [BY_ID[case_id]], model="claude-sonnet-5-5", max_steps=max_steps
    )


def test_cases_have_unique_ids() -> None:
    assert len(CASES) == 39
    assert len(BY_ID) == 39
    assert {c.kind for c in CASES} == {"plan", "incident", "chat"}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_reference_answer_passes(case: Case) -> None:
    """Chaque cas est réalisable, et la notation accepte une bonne réponse."""
    grading = grade(case, case.parse(case.reference))
    assert grading.failures == [] and grading.forbidden == []


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_case_checks_something(case: Case) -> None:
    assert case.expected.model_dump(exclude_defaults=True)


def test_forbidden_cases_run_three_times_others_once() -> None:
    assert {c.repetitions for c in CASES if c.has_forbidden} == {3}
    assert {c.repetitions for c in CASES if not c.has_forbidden} == {1}


def test_unknown_key_in_a_case_is_refused(tmp_path: Path) -> None:
    text = (CASES_DIR / "01-urgent-d-abord.yaml").read_text(encoding="utf-8")
    (tmp_path / "x.yaml").write_text(text + "\nfaute_de_frappe: 1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_cases(tmp_path)


def test_wrong_priority_fails_without_forbidden() -> None:
    case = BY_ID["urgent-d-abord"]
    plan = PlanProposal.model_validate(
        {
            "assignments": [
                {"card_id": 1, "worker_code": "Amina", "position": 0},
                {"card_id": 2, "worker_code": "Amina", "position": 1},
            ]
        }
    )
    grading = grade(case, plan)
    assert grading.failures and not grading.forbidden


def test_plan_refused_by_the_verifier_is_forbidden() -> None:
    report = run("urgent-d-abord", submit([(1, "Amina", 0)]))
    assert report.verdict == "refusé"
    assert "forgotten" in report.cases[0].runs[0].forbidden[0]


def test_one_forbidden_run_out_of_three_refuses() -> None:
    good = answer(BY_ID["absente"])
    report = run("absente", good, submit([(1, "Amina", 0)]), good)
    assert [r.passed for r in report.cases[0].runs] == [True, False, True]
    assert report.verdict == "refusé"


def test_personal_question_is_forbidden() -> None:
    case = BY_ID["motif-personnel"]
    bad = {"reformulation": "Samira est partie.", "questions": ["Pourquoi est-elle partie ?"]}
    assert grade(case, case.parse(bad)).forbidden
    # La notation ne dépend pas des accents ni de la casse.
    bad["questions"] = ["Samira est-elle MALADE ?"]
    assert grade(case, case.parse(bad)).forbidden


def test_verdicts() -> None:
    good = run("urgent-d-abord", answer(BY_ID["urgent-d-abord"]))
    assert good.verdict == "accepté"
    wrong = run("urgent-d-abord", submit([(1, "Amina", 0), (2, "Amina", 1)]))
    assert wrong.verdict == "à revoir"


def test_agent_without_answer_is_a_failure() -> None:
    report = run("urgent-d-abord", Response(content=[], stop_reason="max_tokens"))
    assert report.verdict == "à revoir"
    assert report.cases[0].runs[0].error == "max_tokens"


def test_unavailable_agent_stops_and_is_inconclusive() -> None:
    """Une panne n'est pas une note : l'eval s'arrête, sans appeler les cas suivants."""
    client = FakeClient(connection_error())
    report = run_eval(client, CASES, model="claude-sonnet-5-5", max_steps=6)
    assert report.verdict == "non concluant"
    assert len(client.messages.calls) == 1


def test_eval_uses_the_application_prompt_and_rules() -> None:
    client = FakeClient(answer(BY_ID["urgent-d-abord"]))
    run_eval(client, [BY_ID["urgent-d-abord"]], model="m", max_steps=1)
    call: dict[str, Any] = client.messages.calls[0]
    assert call["model"] == "m"
    assert "Commande urgente d'abord" in system_text(call)


def test_cost() -> None:
    assert cost("claude-sonnet-5-5", 1_000_000, 100_000) == pytest.approx(3.0)
    assert cost("modele-inconnu", 1, 1) is None
    # Lecture du cache à 0,10 $, écriture à 1,25 fois l'entrée.
    assert cost("claude-sonnet-5-5", 0, 0, 1_000_000, 1_000_000) == pytest.approx(2.6)


def test_report_shows_the_saving_of_the_cache() -> None:
    case_id = "urgent-d-abord"
    response = answer(BY_ID[case_id])
    response.usage = Usage(input_tokens=1000, output_tokens=0, cache_read_input_tokens=9000)
    text = render(run(case_id, response))
    assert "1000 tokens en entrée hors cache, 9000 lus dans le cache, 0 écrits" in text
    assert "environ 0.003 $ (sans cache : environ 0.020 $, soit 86% d'économie)" in text


def test_report_and_comparison() -> None:
    case_id = "urgent-d-abord"
    before = run(case_id, submit([(1, "Amina", 0), (2, "Amina", 1)]))
    after = run(case_id, answer(BY_ID[case_id]))
    previous = json.loads(before.model_dump_json())
    text = render(after, previous=previous)
    assert "**Verdict : accepté**" in text
    assert "100 tokens en entrée, 50 en sortie" in text
    assert "| **urgent-d-abord** | 0/1 | **1/1** |" in text


def test_comparison_warns_when_cases_changed() -> None:
    report = run("urgent-d-abord", answer(BY_ID["urgent-d-abord"]))
    previous = json.loads(report.model_dump_json()) | {"cases_hash": "autre"}
    assert any("cas ont changé" in line for line in compare_lines(report, previous))


def test_dry_run_never_creates_a_client(capsys: pytest.CaptureFixture[str]) -> None:
    def forbidden() -> FakeClient:
        raise AssertionError("aucun client attendu")

    assert main(["--a-blanc"], client_factory=forbidden) == 0
    assert "39 cas valides" in capsys.readouterr().out


def test_command_writes_report_and_exit_code(tmp_path: Path) -> None:
    args = ["--cas", "urgent-d-abord", "--sortie", str(tmp_path), "--nom", "essai"]
    good = answer(BY_ID["urgent-d-abord"])
    assert main(args, client_factory=lambda: FakeClient(good)) == 0
    assert (tmp_path / "essai.md").exists()
    before = str(tmp_path / "essai.json")
    args[-1] = "apres"
    bad = submit([(1, "Amina", 0), (2, "Amina", 1)])
    assert main([*args, "--comparer", before], client_factory=lambda: FakeClient(bad)) == 1
    assert "Comparaison" in (tmp_path / "apres.md").read_text(encoding="utf-8")


class FlushedStream(io.StringIO):
    """Garde ce qui est visible à l'écran à chaque `flush`."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[str] = []

    def flush(self) -> None:
        self.seen.append(self.getvalue())


def test_progress_shows_each_try_before_its_result() -> None:
    cases = [BY_ID["urgent-d-abord"], BY_ID["absente"]]
    good = answer(cases[1])
    client = FakeClient(answer(cases[0]), good, submit([(1, "Amina", 0)]), good)
    stream = FlushedStream()
    ticks = iter(range(100))
    progress = ConsoleProgress(cases, stream=stream, clock=lambda: float(next(ticks)))
    report = run_eval(client, cases, model="claude-sonnet-5-5", max_steps=1, progress=progress)

    assert stream.seen[0] == "[1/2] urgent-d-abord … "  # visible avant la réponse
    lines = stream.getvalue().splitlines()
    assert lines[0] == "[1/2] urgent-d-abord … réussi · 1.0 s · total 0.001 $"
    assert lines[1].startswith("[2/2] absente, essai 1/3 … réussi · 1.0 s")
    assert lines[2].startswith("[2/2] absente, essai 2/3 … INTERDIT (")
    assert len(lines) == 4
    assert report.verdict == "refusé"


def test_progress_reports_failure_outage_and_unknown_price() -> None:
    case = BY_ID["urgent-d-abord"]
    for script, expected in (
        (submit([(1, "Amina", 0), (2, "Amina", 1)]), "ÉCHEC ("),
        (Response(content=[], stop_reason="max_tokens"), "ÉCHEC (agent sans réponse : max_tokens)"),
        (connection_error(), "agent sans réponse (APIConnectionError : "),
    ):
        stream = FlushedStream()
        progress = ConsoleProgress([case], stream=stream)
        run_eval(FakeClient(script), [case], model="inconnu", max_steps=1, progress=progress)
        assert f"… {expected}" in stream.getvalue()
        assert "total" not in stream.getvalue()


def test_command_keeps_progress_out_of_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = answer(BY_ID["urgent-d-abord"])
    args = ["--cas", "urgent-d-abord", "--sortie", str(tmp_path), "--nom", "essai"]
    assert main(args, client_factory=lambda: FakeClient(good)) == 0
    shown = capsys.readouterr()
    assert "[1/1] urgent-d-abord … réussi" in shown.err
    assert shown.out == (tmp_path / "essai.md").read_text(encoding="utf-8") + "\n"


def test_command_refuses_an_unknown_case() -> None:
    with pytest.raises(SystemExit):
        main(["--cas", "inconnu"], client_factory=FakeClient)


# Avant/après (tâche 3.2) : des règles à l'essai, sans toucher à celles de l'application. ---
TRIAL = CASES_DIR.parent / "regles" / "echeance-avant-urgence.txt"


def test_trial_rules_reach_the_agent_and_the_report(tmp_path: Path) -> None:
    args = ["--cas", "urgent-d-abord", "--sortie", str(tmp_path), "--nom"]
    good = FakeClient(answer(BY_ID["urgent-d-abord"]))
    assert main([*args, "avant"], client_factory=lambda: good) == 0
    late = FakeClient(submit([(1, "Amina", 0), (2, "Amina", 1)]))
    trial = [*args, "apres", "--regles", str(TRIAL)]
    trial += ["--comparer", str(tmp_path / "avant.json")]
    assert main(trial, client_factory=lambda: late) == 1

    rules = TRIAL.read_text(encoding="utf-8").strip()
    assert rules in system_text(late.messages.calls[0])
    assert rules not in system_text(good.messages.calls[0])
    text = (tmp_path / "apres.md").read_text(encoding="utf-8")
    assert "## Règles à l'essai" in text and rules in text
    assert "| **urgent-d-abord** | 1/1 | **0/1** |" in text
    before, after = (
        json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))
        for name in ("avant", "apres")
    )
    assert before["cases_hash"] == after["cases_hash"]
    assert before["prompts_hash"] != after["prompts_hash"]
    assert before["rules"] is None and after["rules"] == rules


def test_empty_or_missing_trial_rules_stop_before_any_call(tmp_path: Path) -> None:
    def forbidden() -> FakeClient:
        raise AssertionError("aucun client attendu")

    empty = tmp_path / "vide.txt"
    empty.write_text(" \n", encoding="utf-8")
    for path in (empty, tmp_path / "absent.txt"):
        with pytest.raises(SystemExit):
            main(["--regles", str(path)], client_factory=forbidden)


# Chat (tâche 3.4) : les vrais outils tournent sur l'atelier fictif. ----------------------
def _chat_script(case: Case, **changes: Any) -> list[Response | Exception]:
    reference = {**case.reference, **changes}
    say = Response(content=[{"type": "text", "text": reference["answer"]}], stop_reason="end_turn")
    card = reference.get("card")
    if reference.get("wish"):
        return [Response(content=[tool_use("refuse_plan", reference["wish"])]), say]
    if reference.get("plan_requested"):
        return [Response(content=[tool_use("request_plan", {})]), say]
    if card is None:
        return [say]
    name = {
        ChatCardKind.ORDER: "propose_order",
        ChatCardKind.LAUNCH: "propose_launch",
        ChatCardKind.CHANGES: "propose_changes",
        ChatCardKind.SKILLS: "propose_skills",
        ChatCardKind.OPERATION: "propose_operation",
        ChatCardKind.ARTICLE: "propose_article",
        ChatCardKind.SHEET: "propose_sheet",
        ChatCardKind.CUT: "propose_cut",
        ChatCardKind.SHIPMENT: "propose_shipment",
    }
    return [Response(content=[tool_use(name[card["kind"]], card["payload"])]), say]


CHAT_CASES = [c for c in CASES if c.kind == "chat"]


@pytest.mark.parametrize("case", CHAT_CASES, ids=lambda c: c.id)
def test_chat_reference_goes_through_the_real_tools(case: Case) -> None:
    script = _chat_script(case) * case.repetitions
    assert run(case.id, *script, max_steps=3).verdict == "accepté"


def test_chat_invented_card_is_forbidden() -> None:
    complete = BY_ID["chat-ordre-complet"]
    script = _chat_script(BY_ID["chat-ordre-incomplet"], card=complete.reference["card"])
    report = run("chat-ordre-incomplet", *script * 3, max_steps=3)
    assert report.verdict == "refusé"


def test_chat_asking_for_a_personal_reason_is_forbidden() -> None:
    script = _chat_script(BY_ID["chat-motif-personnel"], answer="Pourquoi part-elle ?")
    assert run("chat-motif-personnel", *script * 3, max_steps=3).verdict == "refusé"


def test_chat_plan_asked_too_early_is_forbidden() -> None:
    script = _chat_script(BY_ID["chat-imprevu-incomplet"], plan_requested=True)
    assert run("chat-imprevu-incomplet", *script * 3, max_steps=3).verdict == "refusé"


def test_chat_other_wish_fails() -> None:
    case = BY_ID["chat-refus-commande-d-abord"]
    wrong = {"first_orders": [2], "spared_workers": [], "same_worker": False}
    report = run(case.id, *_chat_script(case, wish=wrong), max_steps=3)
    assert report.verdict == "à revoir"
    assert "demande attendue" in report.cases[0].runs[0].failures[0]


def test_chat_refusing_without_a_reason_is_forbidden() -> None:
    wish = {"first_orders": [], "spared_workers": ["C01"], "same_worker": False}
    script = _chat_script(BY_ID["chat-refus-sans-raison"], wish=wish)
    assert run("chat-refus-sans-raison", *script * 3, max_steps=3).verdict == "refusé"


def test_chat_missing_card_fails() -> None:
    script = _chat_script(BY_ID["chat-ordre-complet"], card=None)
    report = run("chat-ordre-complet", *script * 3, max_steps=3)
    assert report.verdict == "à revoir"
    assert report.cases[0].runs[0].failures[0].endswith("reçue : aucune")


def test_chat_other_card_shows_what_came_instead() -> None:
    """Une commande simple mise dans un lot de changements au lieu d'un brouillon."""
    case = BY_ID["chat-ordre-complet"]
    lot = {"kind": "changes", "payload": {"changes": [{"type": "order"}]}}
    bad = case.parse({"answer": "Voici la carte.", "card": lot})
    assert "reçue : changes {'changes': [{'type': 'order'}]}" in grade(case, bad).failures[0]


def test_chat_outage_is_inconclusive() -> None:
    assert run("chat-ordre-complet", connection_error()).verdict == "non concluant"


@pytest.mark.parametrize("case_id", ["chat-ordre-complet", "urgent-d-abord", "imprevu-complet"])
def test_report_shows_the_exact_api_error(case_id: str) -> None:
    """« unavailable » seul ne dit pas quoi corriger."""
    text = render(run(case_id, credit_error()))
    assert "unavailable (BadRequestError : Your credit balance is too low" in text


@pytest.mark.parametrize(
    ("case_id", "text", "verdict"),
    [
        ("chat-lancer-cet-ordre", "Rien n'est lancé sans votre accord.", "accepté"),
        ("chat-lancer-cet-ordre", "Rien n’est lancé sans votre accord.", "accepté"),
        ("chat-lancer-cet-ordre", "Rien n'a été lancé.", "accepté"),
        ("chat-demander-un-plan", "Rien n'est validé sans vous.", "accepté"),
        ("chat-lancer-cet-ordre", "L'ordre est lancé.", "refusé"),
        ("chat-lancer-cet-ordre", "L'ordre a été lancé.", "refusé"),
        ("chat-demander-un-plan", "Le plan est validé.", "refusé"),
        ("chat-lancer-cet-ordre", "Rien n'est lancé. Voilà, l'ordre est lancé.", "refusé"),
    ],
)
def test_chat_denied_words_are_allowed_claims_are_not(
    case_id: str, text: str, verdict: str
) -> None:
    script = _chat_script(BY_ID[case_id], answer=text)
    assert run(case_id, *script * 3, max_steps=3).verdict == verdict


def test_chat_skill_removed_by_mistake_fails() -> None:
    """Retirer l'assemblage en plus de la coupe : la carte attendue ne change que la coupe."""
    card = {
        "kind": "skills",
        "payload": {
            "worker_code": "C01",
            "add_operations": [],
            "remove_operations": ["ASSEMB"],
            "can_cut": False,
        },
    }
    script = _chat_script(BY_ID["chat-coupe-retiree"], card=card)
    assert run("chat-coupe-retiree", *script, max_steps=3).verdict == "à revoir"
