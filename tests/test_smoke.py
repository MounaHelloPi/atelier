import tomllib
from pathlib import Path

import atelier

ROOT = Path(__file__).resolve().parent.parent

EXPECTED_ENV_VARS = {
    "ANTHROPIC_API_KEY",
    "BOUTIQUE_BASE_URL",
    "BOUTIQUE_API_KEY",
    "WEBHOOK_SECRETS",
    "DATABASE_URL",
}


def _env_example() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def test_package_importable():
    assert atelier.__doc__


def test_version_matches_pyproject():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert atelier.__version__ == pyproject["project"]["version"]


def test_env_example_declares_expected_variables():
    assert EXPECTED_ENV_VARS <= _env_example().keys()


def test_env_example_has_no_anthropic_key():
    assert _env_example()["ANTHROPIC_API_KEY"] == ""


def test_env_file_is_gitignored():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored
