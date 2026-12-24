"""Moteur et sessions SQLAlchemy. PostgreSQL en exploitation, SQLite pour les essais sans serveur
et les outils en mémoire (ADR 0048)."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, StaticPool, create_engine, event, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

import atelier.events  # noqa: F401  (installe les protections du journal)
import atelier.orders  # noqa: F401  (installe le gel des ordres lancés)
import atelier.shipments  # noqa: F401  (installe le gel des envois)
from atelier.models import Base, Card, ProductionOrder

_UNDEFINED_TABLE = "42P01"  # code d'erreur de PostgreSQL


def make_engine(url: str) -> Engine:
    if url in {"sqlite://", "sqlite:///:memory:"}:
        engine = create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})
    else:
        # Connexion vérifiée avant usage : la base peut avoir redémarré entre deux requêtes.
        engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):  # type: ignore[no-untyped-def]
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


def make_session_factory(engine: Engine) -> sessionmaker:  # type: ignore[type-arg]
    return sessionmaker(engine, expire_on_commit=False)


def create_all(engine: Engine) -> None:
    """Pour les tests ; en exploitation, utiliser `alembic upgrade head`."""
    Base.metadata.create_all(engine)


def is_empty(db: Session | Connection) -> bool:
    return all(
        db.execute(select(table).limit(1)).first() is None for table in Base.metadata.sorted_tables
    )


@contextmanager
def trial(session: Session) -> Iterator[None]:
    """Essai complet, puis rien n'est gardé : ni les lignes, ni les numéros d'ordre et de carte.

    PostgreSQL ne rend pas un numéro après une annulation. Sans ce soin, chaque proposition de
    l'assistant sauterait des numéros, et le lot validé n'aurait plus ceux de l'essai. Changer le
    départ d'une séquence, lui, s'annule avec le reste, et fait attendre les autres écritures de
    la même table jusqu'à la fin de l'essai."""
    if session.get_bind().dialect.name == "postgresql":
        for table in (ProductionOrder.__tablename__, Card.__tablename__):
            name = f"{table}_id_seq"
            session.execute(text(f"ALTER SEQUENCE {name} NO CYCLE"))  # verrou, sans autre effet
            last, used = session.execute(text(f"SELECT last_value, is_called FROM {name}")).one()
            following = last + 1 if used else last
            session.execute(text(f"ALTER SEQUENCE {name} RESTART WITH {following}"))
    try:
        yield
    finally:
        session.rollback()


def alembic_ini() -> Path:
    """Dans le dossier de lancement (image Docker), sinon dans le dépôt."""
    candidates = (Path("alembic.ini"), Path(__file__).resolve().parents[2] / "alembic.ini")
    return next(path for path in candidates if path.exists()).resolve()


def upgrade(url: str) -> None:
    """Met cette base, et non celle de `DATABASE_URL`, au niveau du programme."""
    config = Config(str(alembic_ini()))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["ignore_env"] = True
    command.upgrade(config, "head")


def is_missing_table(exc: Exception) -> bool:
    """Migrations pas encore passées sur cette base."""
    if not isinstance(exc, DBAPIError):
        return False
    code = getattr(exc.orig, "sqlstate", None)
    return code == _UNDEFINED_TABLE or "no such table" in str(exc.orig or "")
