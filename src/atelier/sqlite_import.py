"""Reprise d'une ancienne base SQLite dans PostgreSQL (ADR 0048) :
`python -m atelier.sqlite_import /data/atelier.db`.

La source n'est jamais modifiée : c'est une copie qui est mise au niveau du programme, puis lue.
La base d'arrivée doit être vide. Tout est copié et relu dans une seule transaction : au moindre
écart, rien n'est gardé.
"""

import argparse
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic.util import CommandError
from sqlalchemy import Connection, Table, func, inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

from atelier.config import load_settings
from atelier.db import is_empty, make_engine, upgrade
from atelier.i18n import translate
from atelier.models import Base, Event


class ImportRefusedError(RuntimeError):
    """Rien n'a été écrit ; `key` est la clé du message."""

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key, self.params = key, params


def _copy_and_upgrade(source: Path, folder: Path) -> str:
    copy = folder / "reprise.db"
    shutil.copyfile(source, copy)
    # Journal laissé par un arrêt brutal : SQLite s'en sert pour réparer la copie.
    for suffix in ("-journal", "-wal"):
        journal = source.with_name(source.name + suffix)
        if journal.exists():
            shutil.copyfile(journal, copy.with_name(copy.name + suffix))
    url = f"sqlite:///{copy.as_posix()}"
    try:
        upgrade(url)
    except (SQLAlchemyError, CommandError) as exc:
        raise ImportRefusedError("import.error.source") from exc
    return url


def _copy_table(source: Connection, target: Connection, table: Table) -> int:
    ordered = select(table).order_by(*table.primary_key.columns)
    rows = [dict(row) for row in source.execute(ordered).mappings()]
    if rows:
        target.execute(table.insert(), rows)
    if [dict(row) for row in target.execute(ordered).mappings()] != rows:
        raise ImportRefusedError("import.error.table", table=table.name)
    return len(rows)


def _restart_numbering(target: Connection, table: Table) -> None:
    """Les numéros ont été copiés : le prochain suit le plus grand."""
    if target.dialect.name != "postgresql" or "id" not in table.columns:
        return
    last = target.scalar(select(func.max(table.c.id)))
    if last is not None:
        target.execute(
            text("SELECT setval(pg_get_serial_sequence(:table, 'id'), :last)"),
            {"table": target.dialect.identifier_preparer.format_table(table), "last": last},
        )


def import_sqlite(source: Path, target_url: str) -> int:
    """Nombre de lignes copiées."""
    if not source.is_file():
        raise ImportRefusedError("import.error.no_file", path=source)
    target_engine = make_engine(target_url)
    try:
        if not inspect(target_engine).has_table(Event.__tablename__):
            raise ImportRefusedError("demo.error.no_schema")
        with TemporaryDirectory() as folder, target_engine.begin() as target:
            if not is_empty(target):
                raise ImportRefusedError("demo.error.not_empty")
            source_engine = make_engine(_copy_and_upgrade(source, Path(folder)))
            count = 0
            try:
                with source_engine.connect() as rows:
                    for table in Base.metadata.sorted_tables:
                        try:
                            count += _copy_table(rows, target, table)
                            _restart_numbering(target, table)
                        except (SQLAlchemyError, ValueError, LookupError) as exc:
                            raise ImportRefusedError(
                                "import.error.table", table=table.name
                            ) from exc
            finally:
                source_engine.dispose()
            return count
    finally:
        target_engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m atelier.sqlite_import")
    parser.add_argument("source", type=Path, help="ancienne base, par exemple /data/atelier.db")
    args = parser.parse_args(argv)
    settings = load_settings()
    try:
        count = import_sqlite(args.source, settings.database_url)
    except ImportRefusedError as err:
        # Ni ligne ni valeur : prénoms et haché du mot de passe y figureraient.
        print(translate(settings.locale, err.key, **err.params), file=sys.stderr)
        return 1
    print(translate(settings.locale, "import.done", count=count))
    return 0


if __name__ == "__main__":
    sys.exit(main())
