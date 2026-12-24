"""Tâche 1.9 : démo locale avec Docker Compose (ADR 0017).

Ces tests lisent les fichiers de déploiement sans lancer Docker (absent de la CI) :
ils protègent ce qui casserait la démo en silence (base perdue, secret écrit en dur,
migration oubliée, guide qui renvoie vers un écran disparu).
"""

import re
from pathlib import Path

import pytest
import yaml

from atelier.main import create_app
from tests.database import database_url
from tests.test_demo_mode import _ComposeLoader

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "installation.md"


def _compose() -> dict:
    return yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))


def _env(service: dict) -> dict[str, str]:
    return {k: str(v) for k, v in (service.get("environment") or {}).items()}


def test_compose_runs_the_workshop_and_the_fake_shop() -> None:
    services = _compose()["services"]
    assert set(services) == {"atelier", "boutique", "postgres"}
    assert "127.0.0.1:8000:8000" in [str(p) for p in services["atelier"]["ports"]]


@pytest.mark.parametrize("file", ["compose.yaml", "compose.secours.yaml"])
def test_ports_are_bound_to_the_workstation_only(file: str) -> None:
    """Aucun écran ni route `/_mock` n'est ouvert au réseau local (ADR 0034 point 7) : le
    plan B `ATELIER_AUTH=desactivee` n'a de sens que sur le poste seul. Forme longue
    (`host_ip`) comprise."""
    compose = yaml.load((ROOT / file).read_text(encoding="utf-8"), Loader=_ComposeLoader)
    for name, service in compose["services"].items():
        for port in service.get("ports", []):
            if isinstance(port, dict):
                assert port.get("host_ip") == "127.0.0.1", (file, name, port)
            else:
                assert str(port).startswith("127.0.0.1:"), (file, name, port)


def test_database_lives_in_a_named_volume() -> None:
    """Nom fixé : `docker volume ls` montre celui du guide, sans préfixe de projet."""
    compose = _compose()
    atelier, postgres = compose["services"]["atelier"], compose["services"]["postgres"]
    assert _env(atelier)["DATABASE_URL"] == "postgresql+psycopg://atelier@postgres/atelier"
    assert postgres["volumes"] == ["atelier-postgres:/var/lib/postgresql/data"]
    assert compose["volumes"]["atelier-postgres"]["name"] == "atelier-postgres"
    assert atelier["depends_on"]["postgres"]["condition"] == "service_healthy"
    # L'ancienne base SQLite reste lisible pour la reprise (ADR 0048).
    assert "atelier-donnees:/data" in atelier["volumes"]
    assert compose["volumes"]["atelier-donnees"]["name"] == "atelier-donnees"


def test_database_opens_on_the_workstation_only_and_shares_one_password() -> None:
    """Un port pour pgAdmin ou DBeaver, sur le poste seul, autre que 5432, souvent pris."""
    services = _compose()["services"]
    assert services["postgres"]["ports"] == ["127.0.0.1:${ATELIER_DB_PORT:-5433}:5432"]
    password = _env(services["postgres"])["POSTGRES_PASSWORD"]
    assert password == _env(services["atelier"])["PGPASSWORD"] == "${ATELIER_DB_PASSWORD:-atelier}"


def test_workshop_talks_to_the_fake_shop_with_its_test_key() -> None:
    services = _compose()["services"]
    env = _env(services["atelier"])
    assert env["ATELIER_SHOP_URL"] == "http://boutique:8081"
    assert env["ATELIER_SHOP_API_KEY"] == _env(services["boutique"])["WORKSHOP_API_KEY"]
    assert env["ATELIER_SHOP_API_KEY"] == "dev-key"  # clé publique du serveur factice


def test_no_model_key_written_in_compose() -> None:
    atelier = _compose()["services"]["atelier"]
    # Renvoi vers la variable du poste ou du fichier local `.env`, jamais une valeur. Sans
    # clé, la variable est vide : mode secours.
    assert _env(atelier)["ANTHROPIC_API_KEY"] == "${ANTHROPIC_API_KEY:-}"
    assert atelier["env_file"] == [{"path": ".env", "required": False}]
    assert not re.search(r"sk-ant-", (ROOT / "compose.yaml").read_text(encoding="utf-8"))


def test_image_applies_migrations_before_serving() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    cmd = next(line for line in dockerfile.splitlines() if line.startswith("CMD"))
    assert cmd.index("alembic upgrade head") < cmd.index("uvicorn")
    assert "--factory atelier.main:create_app" in cmd
    assert "--host 0.0.0.0" in cmd
    assert re.search(r"^USER \w+", dockerfile, re.MULTILINE), "pas de service en root"


def test_image_installs_the_tested_versions() -> None:
    """Chaque construction de l'image installe les versions figées, pas les dernières publiées."""
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "pip install -c constraints.txt ." in dockerfile
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "-c constraints.txt" in ci, "la CI doit tester les versions de l'image"
    pins = [
        line
        for line in (ROOT / "constraints.txt").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    ]
    assert pins and all(re.fullmatch(r"[a-z0-9.\-]+==[\w.]+", pin) for pin in pins)
    names = {pin.split("==")[0] for pin in pins}
    assert {"anthropic", "fastapi", "sqlalchemy", "alembic", "uvicorn", "psycopg"} <= names


def test_image_context_excludes_secrets_and_local_database() -> None:
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    for pattern in (".env", "*.db", ".git", ".venv"):
        assert pattern in ignored


def test_guide_links_only_to_existing_screens() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    links = set(re.findall(r"http://localhost:8000(/[\w\-/{}]*)", text))
    assert links, "le guide doit donner les adresses des écrans"
    paths = {route.path for route in create_app(database_url=database_url()).routes}
    unknown = {link for link in links if link.rstrip("/") not in paths and link != "/"}
    assert not unknown


def test_guide_covers_the_simple_journey() -> None:
    text = GUIDE.read_text(encoding="utf-8").lower()
    for step in ("docker compose up", "ordre", "pointage", "coupe", "plan", "envoi", "stock"):
        assert step in text
