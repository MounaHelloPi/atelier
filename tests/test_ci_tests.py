"""Choix des tests sur GitHub (ADR 0059)."""

from pathlib import Path

import pytest

from tools.ci_tests import PARTS, SHORT_TESTS, WITHOUT_CODE, runs, touches_code

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "files",
    [
        ["docs/hebergement.md", "docs/adr/0057-atelier-d-essai-sur-internet.md"],
        ["render.yaml", "start.sh", "Dockerfile", "tests/test_hosting.py", ".gitattributes"],
    ],
)
def test_documentation_and_hosting_run_only_the_short_tests(files: list[str]) -> None:
    (only,) = runs(files)
    assert only["options"].split() == list(SHORT_TESTS)


@pytest.mark.parametrize(
    "files",
    [
        ["src/atelier/main.py"],
        ["docs/hebergement.md", "src/atelier/static/atelier.css"],
        ["pyproject.toml"],
        ["constraints.txt"],
        [".github/workflows/ci.yml"],
        ["docs/annexes/openapi-atelier.yaml"],
        ["docs/eval/lot-agent.json"],
        ["un-fichier-inconnu.txt"],
        [],
    ],
)
def test_anything_else_runs_every_test(files: list[str]) -> None:
    assert touches_code(files)
    assert [r["options"] for r in runs(files)] == [
        f"--part={n}/{PARTS}" for n in range(1, PARTS + 1)
    ]


def test_short_tests_exist() -> None:
    for test in SHORT_TESTS:
        path, _, name = test.partition("::")
        assert f"def {name or 'test_'}" in (ROOT / path).read_text(encoding="utf-8")


def test_a_changed_test_file_is_among_the_short_tests() -> None:
    assert {p for p in WITHOUT_CODE if p.startswith("tests/")} <= set(SHORT_TESTS)
