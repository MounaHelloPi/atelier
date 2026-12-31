from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DatabaseError

from atelier.db import make_engine
from atelier.models import Base
from tests.database import database_url

ROOT = Path(__file__).resolve().parent.parent


def _upgrade(tmp_path: Path) -> str:
    url = database_url(tmp_path / "migr.db")
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.upgrade(cfg, "head")
    return url


def test_migration_applies_on_empty_database_and_matches_models(tmp_path: Path) -> None:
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
    for order in ("DELETE FROM event", "UPDATE event SET kind = 'x'", "TRUNCATE event CASCADE"):
        with pytest.raises(DatabaseError, match="append-only"), engine.begin() as conn:
            conn.execute(text(order))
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


def test_migration_0011_keeps_cards_already_used(tmp_path: Path) -> None:
    """La table des cartes est recréée : pointages et plans qui y renvoient restent valables."""
    url = _upgrade(tmp_path)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.downgrade(cfg, "0010")
    engine = make_engine(url)
    with engine.begin() as conn:
        for sql in (
            "INSERT INTO article (id, name) VALUES (1, 'Robe')",
            "INSERT INTO production_order (id, article_id, due_date, urgent, status, instructions)"
            " VALUES (1, 1, '2027-01-10', false, 'in_production', '')",
            "INSERT INTO card (id, order_id, kind, quantity, status)"
            " VALUES (7, 1, 'batch', 10, 'done')",
            "INSERT INTO worker (id, code, first_name, active, can_cut)"
            " VALUES (1, 'W1', 'Test', true, false)",
            "INSERT INTO punch (worker_id, kind, at, card_id)"
            " VALUES (1, 'card_end', '2027-01-04 08:00:00', 7)",
        ):
            conn.execute(text(sql))
    engine.dispose()
    command.upgrade(cfg, "head")
    engine = make_engine(url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT id, quantity, checked_at FROM card")).all() == [
            (7, 10, None)
        ]
        assert conn.execute(text("SELECT card_id FROM punch")).scalar_one() == 7
    engine.dispose()


def test_migration_0013_numbers_defects_already_noted(tmp_path: Path) -> None:
    """Pièces abîmées notées avant la 0013 : une ligne, une saisie, aucune annulée."""
    url = _upgrade(tmp_path)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.downgrade(cfg, "0012")
    engine = make_engine(url)
    with engine.begin() as conn:
        for sql in (
            "INSERT INTO article (id, name) VALUES (1, 'Robe')",
            "INSERT INTO variant (id, article_id, sku) VALUES (1, 1, 'ROBE-M')",
            "INSERT INTO production_order (id, article_id, due_date, urgent, status, instructions)"
            " VALUES (1, 1, '2027-01-10', false, 'in_production', '')",
            "INSERT INTO defect (id, created_at, order_id, variant_id, rework, scrap)"
            " VALUES (4, '2027-01-04 08:00:00', 1, 1, 2, 0)",
        ):
            conn.execute(text(sql))
    engine.dispose()
    command.upgrade(cfg, "head")
    engine = make_engine(url)
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, entry, cancelled_at FROM defect")).all()
        assert rows == [(4, 4, None)]
    engine.dispose()


def test_migration_0014_owner_auth_down_and_up(tmp_path: Path) -> None:
    """Tâche 6.2a : mot de passe et sessions de la propriétaire, montée et descente."""
    from sqlalchemy import inspect

    url = _upgrade(tmp_path)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    engine = create_engine(url)
    assert {"owner_credential", "owner_session"} <= set(inspect(engine).get_table_names())
    engine.dispose()
    command.downgrade(cfg, "0013")
    engine = create_engine(url)
    assert not {"owner_credential", "owner_session"} & set(inspect(engine).get_table_names())
    engine.dispose()
    command.upgrade(cfg, "head")


def test_migration_0014_upgrades_existing_0013_database(tmp_path: Path) -> None:
    """Base existante arrêtée en 0013, avec des données : la 0014 monte sans rien perdre."""
    from sqlalchemy import inspect

    url = database_url(tmp_path / "old.db")
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.upgrade(cfg, "0013")
    engine = make_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO article (id, name) VALUES (1, 'Robe')"))
    engine.dispose()
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert {"owner_credential", "owner_session"} <= set(inspect(engine).get_table_names())
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM article")).scalar_one() == "Robe"
        head = ScriptDirectory.from_config(cfg).get_current_head()
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == head
    engine.dispose()


def test_migration_0023_renames_only_the_starting_workers(tmp_path: Path) -> None:
    """Un prénom changé ou ajouté par la propriétaire reste ; jamais deux fois le même."""
    url = _upgrade(tmp_path)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["ignore_env"] = True
    command.downgrade(cfg, "0022")
    engine = create_engine(url)
    before = {"C01": "Henriette", "C02": "Salma", "C06": "Véronique", "C07": "olfa"}
    with engine.begin() as conn:
        for code, name in before.items():
            conn.execute(
                text(
                    "INSERT INTO worker (code, first_name, active, can_cut) "
                    "VALUES (:code, :name, true, false)"
                ),
                {"code": code, "name": name},
            )
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT code, first_name FROM worker")).all()
    engine.dispose()
    assert {code: name for code, name in rows} == {**before, "C01": "Hela"}
