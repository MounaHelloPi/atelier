"""Moteur et sessions SQLAlchemy, sur PostgreSQL seulement (ADR 0048 et 0054)."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

import atelier.events  # noqa: F401  (installe les protections du journal)
import atelier.orders  # noqa: F401  (installe le gel des ordres lancés)
import atelier.shipments  # noqa: F401  (installe le gel des envois)
from atelier.models import Base, Card, ProductionOrder

_UNDEFINED_TABLE = "42P01"  # code d'erreur de PostgreSQL


def make_engine(url: str) -> Engine:
    # Connexion vérifiée avant usage : la base peut avoir redémarré entre deux requêtes.
    options: dict[str, object] = {}
    if "-pooler." in (make_url(url).host or ""):
        # Neon, adresse « pooled » : une connexion change de session entre deux transactions, une
        # requête préparée par psycopg ne s'y retrouverait pas toujours.
        options["prepare_threshold"] = None
    return create_engine(url, pool_pre_ping=True, connect_args=options)


def make_session_factory(engine: Engine) -> sessionmaker:  # type: ignore[type-arg]
    return sessionmaker(engine, expire_on_commit=False)


def create_all(engine: Engine) -> None:
    """Pour les tests ; en exploitation, utiliser `alembic upgrade head`."""
    Base.metadata.create_all(engine)


def is_empty(db: Session) -> bool:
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


def is_missing_table(exc: Exception) -> bool:
    """Migrations pas encore passées sur cette base."""
    if not isinstance(exc, DBAPIError):
        return False
    return getattr(exc.orig, "sqlstate", None) == _UNDEFINED_TABLE
