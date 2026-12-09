from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DatabaseError

from atelier.models import Base

ROOT = Path(__file__).resolve().parent.parent


def _upgrade(tmp_path: Path) -> str:
    url = f"sqlite:///{(tmp_path / 'migr.db').as_posix()}"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.upgrade(cfg, "head")
    return url


def test_migration_applies_on_empty_sqlite_and_matches_models(tmp_path: Path) -> None:
    engine = create_engine(_upgrade(tmp_path))
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == []


def test_migration_installs_append_only_triggers(tmp_path: Path) -> None:
    engine = create_engine(_upgrade(tmp_path))
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO event (at, kind, entity, entity_id, actor, payload) "
                "VALUES ('2026-12-01 08:00:00', 'k', 'order', 1, 'owner', '{}')"
            )
        )
    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("DELETE FROM event"))
    engine.dispose()


def test_migration_0003_downgrades_and_upgrades_again(tmp_path: Path) -> None:
    from sqlalchemy import inspect

    url = _upgrade(tmp_path)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.downgrade(cfg, "0002")
    engine = create_engine(url)
    columns = {c["name"] for c in inspect(engine).get_columns("card")}
    assert "cut_quantity" not in columns and "batch_number" not in columns
    engine.dispose()
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    columns = {c["name"] for c in inspect(engine).get_columns("card")}
    assert {"cut_quantity", "batch_number"} <= columns
    engine.dispose()
