import re
import subprocess
import tomllib
from pathlib import Path

import atelier

ROOT = Path(__file__).resolve().parent.parent

EXPECTED_ENV_VARS = {"ANTHROPIC_API_KEY", "DATABASE_URL", "WEBHOOK_SECRETS"}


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


def _variables_read_by_the_code() -> set[str]:
    names: set[str] = set()
    for path in (ROOT / "src" / "atelier").rglob("*.py"):
        names |= set(re.findall(r'"(ATELIER_[A-Z_]+)"', path.read_text(encoding="utf-8")))
    return names


def test_env_example_declares_expected_variables():
    assert EXPECTED_ENV_VARS <= _env_example().keys()


def test_env_example_declares_every_variable_read_by_the_code():
    read = _variables_read_by_the_code()
    assert "ATELIER_SHOP_URL" in read
    assert read <= _env_example().keys()


def test_env_example_has_no_stale_variable():
    stale = {"BOUTIQUE_BASE_URL", "BOUTIQUE_API_KEY"}
    assert not stale & _env_example().keys()


def test_env_example_has_no_anthropic_key():
    assert _env_example()["ANTHROPIC_API_KEY"] == ""


def test_env_example_secrets_are_dev_placeholders():
    env = _env_example()
    assert env["ATELIER_SHOP_API_KEY"] in {"", "dev-key"}
    for pair in filter(None, env["WEBHOOK_SECRETS"].split(",")):
        _, _, secret = pair.partition(":")
        assert secret.startswith("dev-"), pair


def test_env_file_is_gitignored():
    result = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT, check=False)
    assert result.returncode == 0
