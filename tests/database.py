"""Base de chaque test, sur PostgreSQL (ADR 0054) : le serveur de Docker, ou celui de
`ATELIER_TEST_DATABASE_URL`. Un test ne connaît que l'adresse rendue ici."""

import os
import uuid
from pathlib import Path

from sqlalchemy import NullPool, create_engine, text
from sqlalchemy.engine import make_url

DOCKER_SERVER = "postgresql+psycopg://atelier:atelier@127.0.0.1:5433/postgres"
SERVER = os.environ.get("ATELIER_TEST_DATABASE_URL") or DOCKER_SERVER
_created: dict[str, str] = {}  # clé du test -> nom de la base


def _run(sql: str) -> list[str]:
    engine = create_engine(SERVER, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        names = [str(row[0]) for row in result] if result.returns_rows else []
    engine.dispose()
    return names


def check_server() -> None:
    """Lève l'erreur de SQLAlchemy si le serveur ne répond pas."""
    _run("SELECT 1")


def database_url(path: Path | None = None) -> str:
    """Une base neuve et vide. `path` : le même chemin redonne la même
    base, pour les tests qui l'ouvrent plusieurs fois."""
    key = str(path) if path is not None else uuid.uuid4().hex
    if key not in _created:
        _created[key] = f"test_{uuid.uuid4().hex}"
        _run(f"CREATE DATABASE {_created[key]}")
    return make_url(SERVER).set(database=_created[key]).render_as_string(hide_password=False)


def existing_databases() -> frozenset[str]:
    return frozenset(_created)


def drop_databases(keep: frozenset[str] = frozenset()) -> None:
    for key in _created.keys() - keep:
        _run(f"DROP DATABASE {_created.pop(key)} WITH (FORCE)")
