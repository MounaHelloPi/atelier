"""Mode démo (tâche 4.4, ADR 0030) : une semaine fictive toujours identique et date simulée."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier import clock
from atelier.blockages import open_blockages
from atelier.board import build_board
from atelier.clock import simulate, to_local, utc_now
from atelier.config import DEMO_SKUS, SettingsError, load_settings
from atelier.db import create_all, make_engine, make_session_factory
from atelier.demo import DatabaseNotEmptyError, fill, main
from atelier.home import build_home
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import (
    Article,
    Base,
    Blockage,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderStatus,
    ProductionOrder,
    Punch,
    PunchKind,
    Shipment,
    Worker,
    utcnow,
)
from atelier.planning.service import current_plan, replay_decision
from atelier.punching import exit_in_progress, is_present, operation_time, punch
from tests.database import database_url
from tests.owner import login_owner

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2027, 1, 15, 8, 0)  # UTC : 9 h à Tunis, le jour de la démo


def _filled() -> Session:
    engine = make_engine(database_url())
    create_all(engine)
    session = make_session_factory(engine)()
    fill(session, NOW)
    session.commit()
    return session


@pytest.fixture(scope="module")
def demo() -> Iterator[Session]:
    session = _filled()
    yield session
    session.close()


@pytest.fixture(autouse=True)
def _real_time_again() -> Iterator[None]:
    yield
    simulate(None)


def _dump(session: Session) -> dict[str, list[tuple[object, ...]]]:
    return {
        t.name: [tuple(r) for r in session.execute(t.select().order_by(*t.primary_key.columns))]
        for t in Base.metadata.sorted_tables
    }


# Données -------------------------------------------------------------------------------
def test_the_week_is_the_same_every_time(demo: Session) -> None:
    again = _filled()
    assert _dump(again) == _dump(demo)
    again.close()


def test_a_database_already_used_is_never_overwritten(session: Session) -> None:
    session.add(Operation(code="X", name="Vraie opération"))
    session.flush()
    before = _dump(session)
    with pytest.raises(DatabaseNotEmptyError):
        fill(session, NOW)
    assert _dump(session) == before


def test_it_is_a_full_week_and_nothing_is_in_the_future(demo: Session) -> None:
    arrivals = demo.scalars(select(Punch).where(Punch.kind == PunchKind.ARRIVAL)).all()
    days = sorted({to_local(p.at).date() for p in arrivals})
    assert [d.isoformat() for d in days] == [
        "2027-01-08",
        "2027-01-11",
        "2027-01-12",
        "2027-01-13",
        "2027-01-14",
        "2027-01-15",
    ]
    for moments in (
        select(Punch.at),
        select(Event.at),
        select(Shipment.entered_at),
        select(Blockage.opened_at),
    ):
        assert max(demo.scalars(moments)) <= NOW


def test_every_situation_worth_showing_is_there(demo: Session) -> None:
    statuses = {o.status for o in demo.scalars(select(ProductionOrder))}
    assert {
        OrderStatus.DRAFT,
        OrderStatus.IN_PRODUCTION,
        OrderStatus.PARTIALLY_DELIVERED,
        OrderStatus.DONE,
    } <= statuses
    assert statuses & {OrderStatus.LAUNCHED, OrderStatus.CUTTING}
    cards = demo.scalars(select(Card)).all()
    assert {c.status for c in cards} == set(CardStatus)
    assert any(c.kind is CardKind.REWORK and c.checked_at for c in cards)
    assert BlockageCause.MATERIAL in {b.cause for b in open_blockages(demo)}
    home = build_home(demo, NOW)
    assert {"launch", "ship"} <= {d.kind for d in home.decisions}
    assert len(home.team) >= 4
    assert sum(1 for row in build_board(demo, NOW) if row.current) >= 3


def test_measured_time_has_replaced_an_estimate(demo: Session) -> None:
    op = demo.scalars(select(Operation).where(Operation.code == "ASSEMB")).one()
    time = operation_time(demo, op.id, estimated_seconds_per_piece=900, min_batches=5)
    assert time.measured_seconds_per_piece is not None


def test_no_lot_starts_before_its_previous_operation_is_done(demo: Session) -> None:
    def at(card: Card, kind: PunchKind) -> datetime | None:
        found = demo.scalars(
            select(Punch.at).where(Punch.card_id == card.id, Punch.kind == kind).order_by(Punch.at)
        ).all()
        return found[0] if found else None

    cards = demo.scalars(select(Card).where(Card.kind == CardKind.BATCH)).all()
    lots: dict[tuple[object, ...], dict[int | None, Card]] = {}
    for c in cards:
        lots.setdefault((c.order_id, c.variant_id, c.batch_number), {})[c.operation_id] = c
    for lot in lots.values():
        order = next(iter(lot.values())).order
        steps = [lot[s.operation_id] for s in order.steps]
        for before, after in zip(steps, steps[1:], strict=False):
            start = at(after, PunchKind.CARD_START)
            if start is not None:
                end = at(before, PunchKind.CARD_END)
                assert end is not None and end <= start


def test_followed_plan_was_checked_by_the_code(demo: Session) -> None:
    plan = current_plan(demo)
    assert plan is not None and plan.decision_event_id is not None
    assert replay_decision(demo, plan.decision_event_id) == []


def test_nothing_triggers_a_paid_call_by_itself(demo: Session) -> None:
    """Une sortie en cours ferait demander un plan à l'agent par la tâche de fond."""
    assert all(exit_in_progress(demo, w, NOW) is None for w in demo.scalars(select(Worker)))


def test_names_stay_out_of_the_journal(demo: Session) -> None:
    workers = demo.scalars(select(Worker)).all()
    assert 1 <= len(workers) <= 12
    assert len({w.first_name for w in workers}) == len(workers)
    text = " ".join(str(e.payload) for e in demo.scalars(select(Event)))
    assert not any(w.first_name in text for w in workers)


# Date simulée --------------------------------------------------------------------------
def test_simulated_time_drives_the_whole_application() -> None:
    simulate(lambda: NOW)
    assert utc_now() == NOW and utcnow() == NOW
    simulate(None)
    assert utc_now().year != 2027 or abs(utcnow() - utc_now()) < timedelta(seconds=2)


def test_start_date_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATELIER_DEMO_NOW", raising=False)
    monkeypatch.delenv("ATELIER_DEMO_SKUS", raising=False)
    assert load_settings().demo_now is None and load_settings().demo_skus == DEMO_SKUS
    monkeypatch.setenv("ATELIER_DEMO_NOW", "2027-01-15T09:00")
    assert load_settings().demo_now == datetime(2027, 1, 15, 9, 0)
    assert load_settings().demo_skus == DEMO_SKUS
    for wrong in ("demain", "2027-01-15T09:00+01:00"):
        monkeypatch.setenv("ATELIER_DEMO_NOW", wrong)
        with pytest.raises(SettingsError):
            load_settings()


@pytest.fixture
def demo_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    url = database_url(tmp_path / "demo.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("ATELIER_DEMO_NOW", "2027-01-15T09:00")
    monkeypatch.delenv("ATELIER_SHOP_URL", raising=False)
    engine = make_engine(url)
    create_all(engine)
    engine.dispose()
    return url


def test_command_then_server_then_restart(
    demo_file: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([]) == 0
    assert main([]) == 1  # déjà remplie : refus
    assert main(["--si-vide"]) == 0  # au redémarrage du conteneur : rien à faire
    capsys.readouterr()

    app = create_app(replan_check_seconds=None)
    with TestClient(app) as client:
        login_owner(client)
        for path in ("/", "/plan", "/machines", "/ordres", "/ouvrieres", "/grand-ecran"):
            page = client.get(path)
            assert page.status_code == 200
            assert translate("fr", "demo.banner") in page.text
        assert "15 janvier" in client.get("/").text
        ready = next(d for d in _home(app).decisions if d.kind == "ship")
        sent = client.post(f"{ready.url}/envois", follow_redirects=False)
        assert sent.status_code == 303  # la boutique en mémoire connaît les références
    later = NOW + timedelta(hours=2)
    with app.state.session_factory() as s:
        worker = next(w for w in s.scalars(select(Worker)) if is_present(s, w, NOW))
        punch(s, worker.code, PunchKind.DEPARTURE, at=later)
        s.commit()

    create_app(replan_check_seconds=None)
    assert utc_now() >= later  # reprise après le dernier pointage, jamais avant


def _home(app):  # type: ignore[no-untyped-def]
    with app.state.session_factory() as s:
        return build_home(s, utc_now())


def test_without_the_variable_nothing_is_simulated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATELIER_DEMO_NOW", raising=False)
    simulate(lambda: NOW)
    app = create_app(database_url=database_url(), replan_check_seconds=None)
    create_all(app.state.engine)
    assert clock.simulated() is None
    with TestClient(app) as client:
        login_owner(client)
        assert translate("fr", "demo.banner") not in client.get("/").text


# Données de départ (ADR 0049) --------------------------------------------------------------
@pytest.mark.parametrize("hour", [6, 20])
def test_starting_data_stop_the_evening_before(session: Session, hour: int) -> None:
    """À toute heure, le même atelier : des lots ouverts depuis hier, personne encore arrivé."""
    now = datetime(2026, 12, 28, hour, 0)  # un lundi
    fill(session, now, play_today=False)
    last = max(session.scalars(select(Punch.at)))
    assert to_local(last).date().isoformat() == "2026-12-25"  # vendredi
    workers = session.scalars(select(Worker)).all()
    assert len(workers) == 6 and not any(is_present(session, w, now) for w in workers)
    cards = session.scalars(select(Card)).all()
    assert any(c.status is CardStatus.PAUSED for c in cards)
    assert not any(c.status is CardStatus.IN_PROGRESS for c in cards)
    assert BlockageCause.MATERIAL in {b.cause for b in open_blockages(session)}


def test_command_fills_the_real_workshop_at_the_real_time(
    demo_file: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ATELIER_DEMO_NOW")
    assert main(["--si-vide"]) == 0
    assert translate("fr", "demo.ready") in capsys.readouterr().out
    engine = make_engine(demo_file)
    with make_session_factory(engine)() as s:
        age = utc_now() - max(s.scalars(select(Punch.at)))
        assert timedelta(0) < age < timedelta(days=5)
        first = s.scalars(select(Event).order_by(Event.id)).all()
    assert main(["--si-vide"]) == 0  # au redémarrage : rien n'est ajouté
    with make_session_factory(engine)() as s:
        assert len(s.scalars(select(Event)).all()) == len(first)
    engine.dispose()
    with TestClient(create_app(replan_check_seconds=None)) as client:
        login_owner(client)
        page = client.get("/")
        assert page.status_code == 200 and translate("fr", "demo.banner") not in page.text


def test_empty_workshop_says_where_to_start() -> None:
    app = create_app(database_url=database_url(), replan_check_seconds=None)
    create_all(app.state.engine)
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        page = c.get("/").text
        assert translate("fr", "setup.title") in page
        assert 'class="rail"' in page  # même image qu'à l'accueil habituel
        assert page.index('href="/journee/equipe"') < page.index('href="/machines"')
        with app.state.session_factory() as s:
            s.add(Worker(code="A1", first_name="Une"))
            s.commit()
        assert c.get("/").text.count(translate("fr", "day.state.done")) == 1
        with app.state.session_factory() as s:
            s.add(Article(name="Hoodie"))
            s.commit()
        assert translate("fr", "setup.title") not in c.get("/").text


# Docker ----------------------------------------------------------------------------------
def test_docker_fills_an_empty_database_before_serving() -> None:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    command = compose["services"]["atelier"]["command"][-1]
    order = [command.index(s) for s in ("alembic upgrade", "atelier.demo --si-vide", "uvicorn")]
    assert order == sorted(order)


class _ComposeLoader(yaml.SafeLoader):
    """`!override` remplace une liste du premier fichier : ici, la liste elle-même."""


_ComposeLoader.add_constructor("!override", lambda loader, node: loader.construct_sequence(node))


def test_docker_fallback_does_not_need_postgresql_nor_the_shop() -> None:
    text = (ROOT / "compose.secours.yaml").read_text(encoding="utf-8")
    demo = yaml.load(text, Loader=_ComposeLoader)
    service = demo["services"]["atelier"]
    environment = service["environment"]
    assert environment["ATELIER_AUTH"] == "desactivee" and environment["ATELIER_DEMO_NOW"]
    assert environment["DATABASE_URL"] == "sqlite:////data/atelier.db"
    assert environment["ATELIER_SHOP_URL"] == ""
    assert service["volumes"] == ["atelier-demo:/data"]
    assert demo["volumes"]["atelier-demo"]["name"] == "atelier-demo"
    assert "depends_on: !override" in text and service["depends_on"] == ["boutique"]
    assert "ANTHROPIC_API_KEY" not in str(demo)
