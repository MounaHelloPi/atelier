"""Tâche 6.3 (ADR 0034 points 5 et 6) : contrôle d'origine des POST et journal des connexions."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from atelier import web_auth
from atelier.auth import HASH_ENV, set_owner_password
from atelier.db import create_all
from atelier.events import AppendOnlyError
from atelier.guards import RefusalLimiter
from atelier.i18n import translate
from atelier.main import create_app
from atelier.models import Base, Event, Operation
from tests.database import database_url
from tests.owner import TEST_HASH, TEST_PASSWORD, define_owner_password, login_owner

FORM = {"Content-Type": "application/x-www-form-urlencoded"}
SELF = "http://testserver"


@pytest.fixture(autouse=True)
def no_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(web_auth, "sleep", record)
    monkeypatch.delenv(HASH_ENV, raising=False)
    return waits


@pytest.fixture
def app() -> FastAPI:
    application = create_app(database_url(), replan_check_seconds=None)
    create_all(application.state.engine)
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, follow_redirects=False) as c:
        yield c


def _counts(app: FastAPI) -> dict[str, int]:
    with app.state.session_factory() as db:
        return {
            t.name: db.scalar(select(func.count()).select_from(t)) or 0
            for t in Base.metadata.sorted_tables
        }


def _events(app: FastAPI) -> list[Event]:
    with app.state.session_factory() as db:
        return list(db.scalars(select(Event).order_by(Event.id)))


def _kinds(app: FastAPI) -> list[str]:
    return [e.kind for e in _events(app)]


def _post(client: TestClient, path: str, body: str, headers: dict[str, str]) -> Any:
    """POST avec les en-têtes donnés seulement : l'`Origin` de la fixture est retiré."""
    client.headers.pop("origin", None)
    return client.post(path, content=body, headers={**FORM, **headers})


OPERATION = ("/operations", "code=ASM&name=Assemblage")
PUNCH = ("/pointage", "code=ZK7Q")
BAD_HEADERS = [
    {},
    {"Origin": "http://evil.example"},
    {"Origin": "null"},
    {"Origin": "http://testserver:8000"},
    {"Referer": "http://evil.example/operations"},
    {"Origin": "http://evil.example", "Referer": f"{SELF}/operations"},
]


def test_fixture_sends_a_same_origin_header(client: TestClient) -> None:
    assert client.headers["origin"] == SELF


@pytest.mark.parametrize("headers", BAD_HEADERS)
@pytest.mark.parametrize(("path", "body"), [OPERATION, PUNCH])
def test_foreign_or_missing_origin_is_refused_with_nothing_written(
    app: FastAPI, client: TestClient, path: str, body: str, headers: dict[str, str]
) -> None:
    login_owner(client)
    before = _counts(app)
    response = _post(client, path, body, headers)
    assert response.status_code == 403
    assert response.text == translate("fr", "auth.error.origin")
    after = _counts(app)
    assert after.pop("event") == before.pop("event") + 1
    assert after == before
    refused = _events(app)[-1]
    assert refused.kind == "post_origin_refused"
    assert refused.payload["path"] == path
    assert refused.payload["reason"] == ("missing" if not headers else "mismatch")


def test_other_port_is_refused(client: TestClient) -> None:
    login_owner(client)
    assert _post(client, *OPERATION, {"Origin": "http://testserver:8001"}).status_code == 403


def test_https_origin_on_the_same_host_and_port_is_accepted(client: TestClient) -> None:
    """Le schéma n'est pas comparé (pas de dépendance à `X-Forwarded-Proto`) : seul
    `hote:port` compte, en `http` ou `https`."""
    login_owner(client)
    assert _post(client, *OPERATION, {"Origin": "https://testserver"}).status_code == 303
    assert _post(client, *OPERATION, {"Origin": "ftp://testserver"}).status_code == 403


def test_valid_origin_wins_over_a_foreign_referer(client: TestClient) -> None:
    """ADR 0034 point 5 : `Referer` n'est lu que si `Origin` est absent."""
    login_owner(client)
    headers = {"Origin": SELF, "Referer": "http://evil.example/page"}
    assert _post(client, *OPERATION, headers).status_code == 303


@pytest.mark.parametrize(
    "raw",
    [
        [(b"origin", SELF.encode()), (b"origin", SELF.encode())],
        [(b"origin", SELF.encode()), (b"origin", b"http://evil.example")],
        [(b"referer", f"{SELF}/a".encode()), (b"referer", f"{SELF}/b".encode())],
    ],
)
def test_duplicated_origin_or_referer_is_refused(
    app: FastAPI, client: TestClient, raw: list[tuple[bytes, bytes]]
) -> None:
    login_owner(client)
    client.headers.pop("origin", None)
    headers = [(b"content-type", b"application/x-www-form-urlencoded"), *raw]
    response = client.post(OPERATION[0], content=OPERATION[1], headers=headers)  # type: ignore[arg-type]
    assert response.status_code == 403
    assert _events(app)[-1].payload["reason"] == "duplicate"


def test_x_forwarded_host_is_ignored(client: TestClient) -> None:
    login_owner(client)
    forged = {"Origin": "http://evil.example", "X-Forwarded-Host": "evil.example"}
    assert _post(client, *OPERATION, forged).status_code == 403
    honest = {"Origin": SELF, "X-Forwarded-Host": "evil.example"}
    assert _post(client, *OPERATION, honest).status_code == 303


def test_host_case_is_ignored(client: TestClient) -> None:
    """Un nom d'hôte ne dépend pas de la casse : `Origin` et `Host` comparés en minuscules."""
    login_owner(client)
    assert _post(client, *OPERATION, {"Origin": "http://TestServer"}).status_code == 303


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 21, 9, 0, 5, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def test_refusals_write_one_line_per_minute_with_a_counter(
    app: FastAPI, client: TestClient
) -> None:
    clock = FakeClock()
    app.state.refusal_limiter = RefusalLimiter(clock)
    define_owner_password(app)
    for _ in range(11):
        _post(client, *OPERATION, {"Origin": "http://evil.example"})
    refused = [e for e in _events(app) if e.kind == "post_origin_refused"]
    assert len(refused) == 1
    assert "suppressed" not in refused[0].payload
    _post(client, *OPERATION, {})  # autre motif : sa propre ligne
    clock.now += timedelta(minutes=1)
    _post(client, *OPERATION, {"Origin": "http://evil.example"})
    refused = [e for e in _events(app) if e.kind == "post_origin_refused"]
    assert [e.payload.get("reason") for e in refused] == ["mismatch", "missing", "mismatch"]
    assert refused[-1].payload["suppressed"] == 10
    assert "evil" not in repr([e.payload for e in refused])


def test_access_denied_is_limited_by_path_family(app: FastAPI, client: TestClient) -> None:
    app.state.refusal_limiter = RefusalLimiter(FakeClock())
    define_owner_password(app)
    for _ in range(5):
        client.get("/ordres")
    client.post("/operations", content="code=X", headers=FORM)
    denied = [e for e in _events(app) if e.kind == "access_denied"]
    assert [e.payload["path"] for e in denied] == ["/ordres", "/operations"]


def test_localhost_and_127_are_two_different_origins(app: FastAPI) -> None:
    login_owner(TestClient(app))  # mot de passe défini
    with TestClient(app, base_url="http://localhost:8000", follow_redirects=False) as c:
        login_owner(c)
        refused = _post(c, *OPERATION, {"Origin": "http://127.0.0.1:8000"})
        assert refused.status_code == 403
        accepted = _post(c, *OPERATION, {"Origin": "http://localhost:8000"})
        assert accepted.status_code == 303
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Operation)) == 1


def test_same_host_referer_alone_is_accepted(app: FastAPI, client: TestClient) -> None:
    """Navigateur qui n'envoie pas `Origin` : le `Referer` du même hôte suffit."""
    login_owner(client)
    response = _post(client, *OPERATION, {"Referer": f"{SELF}/operations?x=1"})
    assert response.status_code == 303
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Operation)) == 1


def test_plain_form_post_with_same_origin_still_works(app: FastAPI, client: TestClient) -> None:
    """Formulaire classique sans JavaScript (ADR 0027) : seul l'`Origin` du navigateur."""
    login_owner(client)
    assert client.post(OPERATION[0], content=OPERATION[1], headers=FORM).status_code == 303
    assert client.post(PUNCH[0], content=PUNCH[1], headers=FORM).status_code != 403
    assert "post_origin_refused" not in _kinds(app)


def test_htmx_post_is_checked_too(app: FastAPI, client: TestClient) -> None:
    login_owner(client)
    htmx = {"HX-Request": "true"}
    assert _post(client, *PUNCH, {**htmx, "Origin": "http://evil.example"}).status_code == 403
    assert _post(client, *PUNCH, {**htmx, "Origin": SELF}).status_code != 403


def test_origin_is_checked_before_the_session(app: FastAPI, client: TestClient) -> None:
    """Sans session et d'une autre origine : 403, pas de redirection vers la connexion."""
    define_owner_password(app)
    assert _post(client, *OPERATION, {"Origin": "http://evil.example"}).status_code == 403


def test_login_and_logout_also_need_the_origin(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    body = f"password={TEST_PASSWORD}&suite=/"
    assert _post(client, "/connexion", body, {}).status_code == 403
    assert _post(client, "/deconnexion", "", {"Origin": "http://evil.example"}).status_code == 403
    assert "owner_login" not in _kinds(app)


def test_get_requests_need_no_origin(client: TestClient, app: FastAPI) -> None:
    define_owner_password(app)
    del client.headers["origin"]
    assert client.get("/pointage").status_code == 200
    assert client.get("/grand-ecran").status_code == 200


def test_login_success_failure_and_logout_are_logged(
    app: FastAPI, client: TestClient, no_wait: list[float]
) -> None:
    define_owner_password(app)
    failed = client.post("/connexion", content="password=mauvais-mot&suite=/", headers=FORM)
    assert failed.status_code == 401
    assert no_wait == [web_auth.FAILURE_DELAY_SECONDS]
    ok = client.post("/connexion", content=f"password={TEST_PASSWORD}&suite=/", headers=FORM)
    assert ok.status_code == 303
    assert client.post("/deconnexion").status_code == 303
    assert _kinds(app) == [
        "owner_password_set",
        "owner_login_failed",
        "owner_login",
        "owner_logout",
    ]
    login, logout = _events(app)[2:]
    assert login.actor == logout.actor == "owner"
    assert login.entity_id == logout.entity_id != 0


def test_failures_never_lock_the_owner(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    for _ in range(5):
        client.post("/connexion", content="password=mauvais-mot&suite=/", headers=FORM)
    ok = client.post("/connexion", content=f"password={TEST_PASSWORD}&suite=/", headers=FORM)
    assert ok.status_code == 303


def test_access_denied_has_method_and_path_only(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    client.get("/ordres?secret=valeur")
    client.post("/operations", content="code=SECRET&name=corps", headers=FORM)
    denied = [e for e in _events(app) if e.kind == "access_denied"]
    assert [e.payload for e in denied] == [
        {"method": "GET", "path": "/ordres"},
        {"method": "POST", "path": "/operations"},
    ]


def test_public_requests_write_nothing(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    before = _counts(app)["event"]
    client.get("/health")
    client.get("/pointage")
    client.get("/grand-ecran")
    client.get("/connexion")
    client.post("/pointage", content="code=INCONNU", headers=FORM)
    assert _counts(app)["event"] == before


def test_password_set_is_logged_without_the_hash(app: FastAPI) -> None:
    with app.state.session_factory() as db:
        set_owner_password(db, TEST_HASH)
        db.commit()
    (event,) = _events(app)
    assert event.kind == "owner_password_set"
    assert event.payload == {}


def test_no_password_hash_token_nor_cookie_in_the_whole_journal(
    app: FastAPI, client: TestClient
) -> None:
    """Parcours complet, puis recherche du mot de passe, du haché et des jetons dans tout le
    journal, colonne par colonne, en texte brut."""
    define_owner_password(app)
    client.post("/connexion", content="password=mauvais-mot-tente&suite=/", headers=FORM)
    client.post("/connexion", content=f"password={TEST_PASSWORD}&suite=/", headers=FORM)
    token = client.cookies["atelier_session"]
    client.get("/")
    client.post("/deconnexion")
    client.cookies.set("atelier_session", token)
    client.get("/ordres")
    _post(client, *OPERATION, {"Origin": "http://evil.example"})
    with app.state.session_factory() as db:
        rows = db.execute(text("SELECT * FROM event")).all()
    dump = "\n".join(repr(tuple(r)) for r in rows)
    assert len(rows) >= 6
    for secret in (TEST_PASSWORD, "mauvais-mot-tente", TEST_HASH, TEST_HASH.split(":")[-1], token):
        assert secret not in dump


def test_journal_stays_append_only(app: FastAPI, client: TestClient) -> None:
    define_owner_password(app)
    with app.state.session_factory() as db:
        event = db.scalars(select(Event)).one()
        event.kind = "autre"
        with pytest.raises(AppendOnlyError):
            db.flush()
