"""Mode démo choisi à l'écran (tâche 8.12, ADR 0044) : deux bases, deux heures, une connexion."""

import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from atelier import demo_mode
from atelier.clock import running_at, simulate, simulated, utc_now
from atelier.db import create_all, make_engine, make_session_factory
from atelier.demo_mode import DemoModeError, demo_path
from atelier.main import create_app
from atelier.models import Article, Event, Punch, Setting, Worker
from atelier.punching import create_worker
from tests.owner import login_owner
from tests.test_machines import FORM, text


def _fake_migrate(path: Path, _start: datetime) -> None:
    engine = make_engine(f"sqlite:///{path.as_posix()}")
    create_all(engine)
    engine.dispose()


def _fake_fill(path: Path, _start: datetime) -> None:
    """Une ouvrière suffit : la vraie semaine est testée dans `test_demo_mode.py`."""
    engine = make_engine(f"sqlite:///{path.as_posix()}")
    with make_session_factory(engine)() as s:
        create_worker(s, "DEM1", "Démo", actor="owner")
        s.commit()
    engine.dispose()


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("ATELIER_DEMO_NOW", raising=False)
    monkeypatch.setattr(demo_mode, "migrate", _fake_migrate)
    monkeypatch.setattr(demo_mode, "fill", _fake_fill)
    return tmp_path / "atelier.db"


def _open(base: Path) -> TestClient:
    app = create_app(database_url=f"sqlite:///{base.as_posix()}", replan_check_seconds=None)
    create_all(app.state.engine)
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def client(base: Path) -> Iterator[TestClient]:
    with _open(base) as c:
        login_owner(c)
        with c.app.state.session_factory() as s:  # type: ignore[attr-defined]
            create_worker(s, "R01", "Réelle", actor="owner")
            s.commit()
        yield c


def _post(client: TestClient, url: str, body: str = "") -> int:
    return client.post(url, content=body, headers=FORM).status_code


def test_switching_keeps_both_workshops_and_the_login(client: TestClient, base: Path) -> None:
    assert text("demo.banner") not in client.get("/ouvrieres").text
    assert _post(client, "/parametres/demo") == 303
    page = client.get("/ouvrieres")
    assert page.status_code == 200  # même session, alors que la démo est en janvier 2027
    assert text("demo.banner") in page.text
    assert "DEM1" in page.text and "R01" not in page.text
    assert _post(client, "/ouvrieres", "code=DEM2&first_name=Ajout") == 303

    assert _post(client, "/parametres/demo/quitter") == 303
    page = client.get("/ouvrieres").text
    assert "R01" in page and "DEM1" not in page and text("demo.banner") not in page

    assert _post(client, "/parametres/demo") == 303
    assert "DEM2" in client.get("/ouvrieres").text  # rien d'effacé en changeant de mode
    assert demo_path(f"sqlite:///{base.as_posix()}") == base.with_name("atelier-demo.db")


def test_both_workshops_have_the_same_screens(client: TestClient) -> None:
    """Retour d'essai du 24 décembre : la démo ne diffère que par ses données."""

    def links() -> list[list[str]]:
        pages = [client.get(url).text.split("<body", 1)[1] for url in ("/plus", "/a-faire")]
        return [re.findall(r'<a [^>]*href="([^"]+)"', page) for page in pages]

    real = links()
    _post(client, "/parametres/demo")
    back = "/parametres"  # le retour, dans le bandeau de la démo
    demo = links()
    assert [page[0] for page in demo] == [back, back]
    assert [page[1:] for page in demo] == real


def test_each_workshop_has_its_own_time(client: TestClient) -> None:
    _post(client, "/pointage", "code=R01&action=arrival")
    _post(client, "/parametres/demo")
    _post(client, "/pointage", "code=DEM1&action=arrival")
    _post(client, "/parametres/demo/quitter")
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        punch = s.scalars(select(Punch)).one()  # le pointage de démo n'est pas ici
        real = datetime.now().year, datetime.now().month
        assert (punch.at.year, punch.at.month) == real
        kinds = {e.kind: e.at for e in s.scalars(select(Event))}
        assert {"demo_mode.on", "demo_mode.off"} <= kinds.keys()
        assert (kinds["demo_mode.off"].year, kinds["demo_mode.off"].month) == real


def test_reset_starts_the_demo_again_and_never_touches_the_workshop(client: TestClient) -> None:
    _post(client, "/parametres/demo")
    _post(client, "/ouvrieres", "code=DEM2&first_name=Ajout")
    assert _post(client, "/parametres/demo/zero") == 303
    page = client.get("/ouvrieres").text
    assert "DEM1" in page and "DEM2" not in page
    _post(client, "/parametres/demo/quitter")
    assert "R01" in client.get("/ouvrieres").text


def test_mode_survives_a_restart(client: TestClient, base: Path) -> None:
    _post(client, "/parametres/demo")
    with _open(base) as again:
        again.cookies = client.cookies
        assert "DEM1" in again.get("/ouvrieres").text


def test_workshop_started_in_demo_mode_can_be_left(
    client: TestClient, base: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Commande Docker de la démo (ADR 0046) : le retour à l'atelier réel reste possible."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{base.as_posix()}")
    assert demo_mode.main() == 0
    with _open(base) as again:
        again.cookies = client.cookies
        page = again.get("/").text
        assert text("demo.banner") in page and text("settings.demo.leave") in page
        assert text("settings.demo.leave") not in again.get("/pointage").text
        assert "/parametres/demo/quitter" in again.get("/parametres").text
        assert _post(again, "/parametres/demo/quitter") == 303
        page = again.get("/ouvrieres").text
        assert "R01" in page and text("settings.demo.leave") not in page


def test_command_refuses_a_mode_fixed_at_startup(
    base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{base.as_posix()}")
    monkeypatch.setenv("ATELIER_DEMO_NOW", "2027-01-15T09:00")
    assert demo_mode.main() == 1
    assert capsys.readouterr().err and not base.exists()


def test_failure_changes_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_path: Path, _start: datetime) -> None:
        raise DemoModeError("settings.error.failed")

    monkeypatch.setattr(demo_mode, "fill", broken)
    response = client.post("/parametres/demo", content="", headers=FORM)
    assert response.status_code == 422 and text("settings.error.failed") in response.text
    assert "R01" in client.get("/ouvrieres").text
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.get(Setting, demo_mode.KEY) is None
    monkeypatch.setattr(demo_mode, "fill", _fake_fill)
    assert _post(client, "/parametres/demo") == 303  # le verrou est rendu


def test_every_screen_still_asks_for_the_password(client: TestClient) -> None:
    client.cookies.clear()
    for url in ("/parametres/demo", "/parametres/demo/quitter", "/parametres/demo/zero"):
        response = client.post(url, content="", headers=FORM)
        assert response.headers["location"].startswith("/connexion")
    login_owner(client)
    _post(client, "/parametres/demo")
    client.cookies.clear()
    assert client.get("/ouvrieres").headers["location"].startswith("/connexion")
    assert client.get("/pointage").status_code == 200


def test_mode_fixed_at_startup_cannot_be_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATELIER_DEMO_NOW", "2027-01-15T09:00")
    try:
        with _open(tmp_path / "x.db") as c:
            login_owner(c)
            assert text("settings.demo.fixed") in c.get("/parametres").text
            assert _post(c, "/parametres/demo/quitter") == 404
    finally:
        simulate(None)


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:", "postgresql://h/b"])
def test_no_second_database_without_a_file(url: str) -> None:
    assert demo_path(url) is None


def test_own_clock_is_limited_to_its_block() -> None:
    at = datetime(2027, 1, 15, 8, 0)
    simulate(lambda: at)
    try:
        with running_at(None):
            assert simulated() is None and utc_now() != at
        assert utc_now() == at
    finally:
        simulate(None)


def test_empty_workshop_says_where_to_start(base: Path) -> None:
    with _open(base) as c:
        login_owner(c)
        page = c.get("/").text
        assert text("setup.title") in page and 'href="/parametres"' in page
        assert 'class="rail"' in page  # même image qu'à l'accueil de la démo
        assert page.index('href="/journee/equipe"') < page.index('href="/machines"')
        with c.app.state.session_factory() as s:  # type: ignore[attr-defined]
            s.add(Worker(code="A1", first_name="Une"))
            s.commit()
        assert c.get("/").text.count(text("day.state.done")) == 1
        with c.app.state.session_factory() as s:  # type: ignore[attr-defined]
            s.add(Article(name="Hoodie"))
            s.commit()
        assert text("setup.title") not in c.get("/").text
