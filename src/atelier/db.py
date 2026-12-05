"""Moteur et sessions SQLAlchemy."""

from sqlalchemy import Engine, StaticPool, create_engine, event
from sqlalchemy.orm import sessionmaker

import atelier.events  # noqa: F401  (installe les protections du journal)
import atelier.orders  # noqa: F401  (installe le gel des ordres lancés)
import atelier.shipments  # noqa: F401  (installe le gel des envois)
from atelier.models import Base


def make_engine(url: str) -> Engine:
    kwargs: dict[str, object] = {}
    if url in {"sqlite://", "sqlite:///:memory:"}:
        kwargs = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    engine = create_engine(url, **kwargs)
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
