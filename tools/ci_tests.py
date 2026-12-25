"""Tests à lancer sur GitHub selon les fichiers changés (ADR 0059).

La CI donne la liste des fichiers sur l'entrée standard :
`git diff --name-only --no-renames HEAD^1 HEAD | python -m tools.ci_tests`.
Un fichier inconnu ici compte comme du code : dans le doute, tous les tests passent.
"""

import json
import sys
from collections.abc import Iterable
from fnmatch import fnmatchcase

PARTS = 3  # machines qui se partagent la suite complète

# Documentation et hébergement : rien que l'application exécute. `*` traverse les dossiers.
WITHOUT_CODE = (
    "docs/*.md",
    ".claude/*",
    "CLAUDE.md",
    "README.md",
    "SPEC.md",
    ".gitattributes",
    ".dockerignore",
    "Dockerfile",
    "compose.yaml",
    "render.yaml",
    "start.sh",
    "tools/docker/*",
    "tests/test_docker.py",
    "tests/test_hosting.py",
)
# Les seuls tests qui lisent ces fichiers : quelques secondes.
SHORT_TESTS = (
    "tests/test_docker.py",
    "tests/test_hosting.py",
    "tests/test_smoke.py",
    "tests/test_starting_data.py::test_docker_fills_an_empty_database_before_serving",
)


def touches_code(files: Iterable[str]) -> bool:
    """Une liste vide vaut du code : on ne sait pas ce qui a changé."""
    names = [name for name in files if name]
    return not names or any(
        not any(fnmatchcase(name, pattern) for pattern in WITHOUT_CODE) for name in names
    )


def runs(files: Iterable[str]) -> list[dict[str, str]]:
    """Un élément par machine : son nom à l'écran et ce que pytest reçoit."""
    if not touches_code(files):
        return [{"nom": "sans code", "options": " ".join(SHORT_TESTS)}]
    return [
        {"nom": f"{n} sur {PARTS}", "options": f"--part={n}/{PARTS}"} for n in range(1, PARTS + 1)
    ]


if __name__ == "__main__":
    print(json.dumps(runs(sys.stdin.read().splitlines()), ensure_ascii=False))
