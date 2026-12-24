"""Base PostgreSQL jetable pour un outil : même moteur que l'atelier, jamais sa base (ADR 0054).

Créée sur le serveur de `DATABASE_URL` (celui de Docker par défaut), effacée à la fin.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, NullPool, create_engine, text
from sqlalchemy.engine import make_url

from atelier.config import load_settings
from atelier.db import create_all, make_engine


@contextmanager
def scratch_database() -> Iterator[Engine]:
    """Tables créées, aucune donnée."""
    server = make_url(load_settings().database_url).set(database="postgres")
    name = f"essai_{uuid.uuid4().hex}"
    admin = create_engine(server, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    engine = make_engine(server.set(database=name).render_as_string(hide_password=False))
    try:
        create_all(engine)
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
