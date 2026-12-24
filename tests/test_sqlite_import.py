"""Reprise d'une ancienne base SQLite (ADR 0048). Avec `ATELIER_TEST_DATABASE_URL`, l'arrivée est
un vrai PostgreSQL ; la source est toujours un fichier SQLite."""

from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from atelier.db import make_engine, make_session_factory, upgrade
from atelier.demo import fill
from atelier.i18n import translate
from atelier.models import Base, ChatAuthor, ChatMessage, Setting
from atelier.punching import create_worker
from atelier.sqlite_import import main
from tests.database import database_url

NOW = datetime(2027, 1, 15, 8, 0)


def _rows(url: str) -> dict[str, list[dict[str, object]]]:
    engine = make_engine(url)
    with engine.connect() as conn:
        rows = {
            t.name: [
                dict(r)
                for r in conn.execute(t.select().order_by(*t.primary_key.columns)).mappings()
            ]
            for t in Base.metadata.sorted_tables
        }
    engine.dispose()
    return rows


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "ancienne.db"
    url = f"sqlite:///{path.as_posix()}"
    upgrade(url)
    engine = make_engine(url)
    with make_session_factory(engine)() as s:
        fill(s, NOW)
        question = ChatMessage(at=NOW, author=ChatAuthor.OWNER, text="Où en est-on ? Été, œuf")
        s.add_all([question, Setting(key="k", value="v")])
        s.flush()
        s.add(ChatMessage(at=NOW, author=ChatAuthor.AGENT, text="Ça va", reply_to_id=question.id))
        s.commit()
    engine.dispose()
    return path


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = database_url(tmp_path / "neuve.db")
    monkeypatch.setenv("DATABASE_URL", url)
    return url


def test_everything_is_copied_and_the_workshop_goes_on(
    source: Path, target: str, capsys: pytest.CaptureFixture[str]
) -> None:
    upgrade(target)
    before = source.read_bytes()
    assert main([str(source)]) == 0
    rows = _rows(target)
    assert rows == _rows(f"sqlite:///{source.as_posix()}")
    count = sum(len(r) for r in rows.values())
    assert translate("fr", "import.done", count=count) in capsys.readouterr().out
    assert source.read_bytes() == before
    engine = make_engine(target)
    with make_session_factory(engine)() as s:
        last = max(int(str(r["id"])) for r in rows["worker"])
        assert create_worker(s, "NEUVE", "Après", actor="owner").id == last + 1
        s.commit()
    engine.dispose()
    assert main([str(source)]) == 1  # jamais par-dessus des données
    assert translate("fr", "demo.error.not_empty") in capsys.readouterr().err


def test_an_older_version_is_brought_up_to_date_on_a_copy(source: Path, target: str) -> None:
    from alembic import command
    from alembic.config import Config

    from atelier.db import alembic_ini

    config = Config(str(alembic_ini()))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{source.as_posix()}")
    config.attributes["ignore_env"] = True
    command.downgrade(config, "0015")
    before = source.read_bytes()
    upgrade(target)
    assert main([str(source)]) == 0
    assert source.read_bytes() == before
    assert len(_rows(target)["worker"]) == 6


def test_refusals_write_nothing_and_name_no_one(
    source: Path, target: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(source)]) == 1
    assert translate("fr", "demo.error.no_schema") in capsys.readouterr().err
    upgrade(target)
    assert main([str(tmp_path / "absent.db")]) == 1
    assert "absent.db" in capsys.readouterr().err
    other = tmp_path / "autre.db"
    other.write_text("pas une base", encoding="utf-8")
    assert main([str(other)]) == 1
    assert translate("fr", "import.error.source") in capsys.readouterr().err

    engine = make_engine(f"sqlite:///{source.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("UPDATE punch SET kind = 'inconnu' WHERE id = 1"))
        name = conn.execute(text("SELECT first_name FROM worker")).scalar()
    engine.dispose()
    assert main([str(source)]) == 1
    shown = capsys.readouterr().err
    assert translate("fr", "import.error.table", table="punch") in shown and str(name) not in shown
    assert not any(_rows(target).values())
