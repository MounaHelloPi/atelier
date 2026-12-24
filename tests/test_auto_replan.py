"""Tâche 2.2 : nouveau plan proposé après 30 minutes de sortie sans retour, jamais en double."""

import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session, sessionmaker

from atelier.config import SettingsError, load_settings
from atelier.db import create_all, make_engine, make_session_factory
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Article, Event, Operation, Plan, PlanStatus, PunchKind, Worker
from atelier.planning.auto import replan_after_exits
from atelier.planning.service import set_skills
from atelier.punching import create_worker, punch
from tests.database import database_url
from tests.fake_anthropic import FakeClient
from tests.owner import login_owner

T0 = datetime(2027, 1, 4, 8, 0)
EXIT_AT = T0 + timedelta(hours=1)


def _seed(s: Session) -> None:
    """A1 et B2 arrivées ; A1 sort à 9 h (UTC). Aucune carte : le plan proposé est vide."""
    s.add_all([Operation(code="ASM", name="Assemblage"), Article(name="Hoodie")])
    for code in ("A1", "B2"):
        create_worker(s, code, f"Prénom{code}", actor="owner")
        punch(s, code, PunchKind.ARRIVAL, at=T0)
    set_skills(s, s.query(Worker).filter_by(code="A1").one(), set(), can_cut=False, actor="owner")
    punch(s, "A1", PunchKind.EXIT, at=EXIT_AT)
    s.commit()


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    engine = make_engine(database_url())
    create_all(engine)
    f = make_session_factory(engine)
    with f() as s:
        _seed(s)
    yield f
    engine.dispose()


def _run(factory: Callable[[], Session], minutes_after_exit: int) -> object:
    at = EXIT_AT + timedelta(minutes=minutes_after_exit)
    return replan_after_exits(factory, at=at, minutes=30, min_batches=5)


def no_agent() -> FakeClient:
    raise AssertionError("le plan automatique n'appelle pas l'agent")


def _plans(factory: Callable[[], Session]) -> list[Plan]:
    with factory() as s:
        return s.query(Plan).all()


def test_no_plan_before_30_minutes(factory: Callable[[], Session]) -> None:
    assert _run(factory, 29) is None
    assert _plans(factory) == []


def test_plan_proposed_at_30_minutes_then_never_twice(factory: Callable[[], Session]) -> None:
    decision = _run(factory, 30)
    assert decision is not None
    plans = _plans(factory)
    assert [p.status for p in plans] == [PlanStatus.PROPOSED]  # à valider par la propriétaire
    with factory() as s:
        decision_event = s.query(Event).filter_by(kind="plan.decision").one()
        assert decision_event.actor == "code"
        # La photo vue par le code : A1 sortie, donc absente pour le plan ; aucun prénom.
        workers = {w["code"]: w for w in decision_event.payload["snapshot"]["workers"]}
        assert workers["A1"]["present"] is False and workers["A1"]["out"] is True
        assert workers["B2"]["present"] is True
        assert "PrénomA1" not in str(decision_event.payload)
        assert s.query(Event).filter_by(kind="plan.auto_requested").count() == 1
        # Le plan proposé est refusé par la propriétaire : la même sortie ne relance rien.
        s.query(Plan).one().status = PlanStatus.REJECTED
        s.commit()
    assert _run(factory, 45) is None


def test_no_request_while_a_plan_waits_for_validation(factory: Callable[[], Session]) -> None:
    with factory() as s:
        s.add(Plan(status=PlanStatus.PROPOSED))
        s.commit()
    assert _run(factory, 40) is None
    with factory() as s:
        # Rien n'est noté : quand le plan en attente sera traité, la demande pourra partir.
        assert s.query(Event).filter_by(kind="plan.auto_requested").count() == 0
        s.query(Plan).one().status = PlanStatus.REJECTED
        s.commit()
    assert _run(factory, 41) is not None


def test_no_request_after_the_return(factory: Callable[[], Session]) -> None:
    with factory() as s:
        punch(s, "A1", PunchKind.RETURN, at=EXIT_AT + timedelta(minutes=10))
        s.commit()
    assert _run(factory, 40) is None


def test_threshold_comes_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_settings().exit_replan_minutes == 30
    monkeypatch.setenv("ATELIER_EXIT_REPLAN_MINUTES", "45")
    assert load_settings().exit_replan_minutes == 45
    monkeypatch.setenv("ATELIER_EXIT_REPLAN_MINUTES", "0")
    with pytest.raises(SettingsError):
        load_settings()


def test_background_task_of_the_application_proposes_the_plan(tmp_path: Path) -> None:
    # Base dans un fichier : la tâche de fond et le test lisent par des connexions distinctes.
    app = create_app(
        database_url=database_url(tmp_path / "atelier.db"),
        clock=lambda: EXIT_AT + timedelta(minutes=31),
        agent_client=no_agent,
        replan_check_seconds=0.05,
    )
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        _seed(s)
    with TestClient(app) as http:
        login_owner(http)
        deadline = time.monotonic() + 5
        while not _plans(app.state.session_factory) and time.monotonic() < deadline:
            time.sleep(0.05)
        # La propriétaire voit pourquoi un plan attend, sans code ni prénom.
        page = http.get("/plan").text
        assert escape(translate("fr", "plan.auto_note", minutes=30)) in page
    assert [p.status for p in _plans(app.state.session_factory)] == [PlanStatus.PROPOSED]
