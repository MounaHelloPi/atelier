"""Soucis (tâche 8.9) : une question par écran, un clic pour déclarer, un clic pour lever."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from atelier.db import create_all
from atelier.machines import add_machine
from atelier.main import create_app
from atelier.models import Blockage, Machine
from atelier.stoppages import build_troubles
from tests.owner import login_owner
from tests.test_blockages import NOW, _workshop
from tests.test_machines import FORM, text


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url="sqlite://", clock=lambda: NOW, replan_check_seconds=None)
    create_all(app.state.engine)
    with app.state.session_factory() as s:
        app.state.ids = _workshop(s)
        for name in ("Piqueuse 1", "Piqueuse 2"):
            add_machine(s, name, app.state.ids["ASM"], actor="owner")
        s.commit()
    with TestClient(app, follow_redirects=False) as c:
        login_owner(c)
        c.app_state = app.state  # type: ignore[attr-defined]
        yield c


def _post(client: TestClient, url: str, body: str) -> int:
    return client.post(url, content=body, headers=FORM).status_code


def _troubles(client: TestClient) -> list[tuple[str, int, int]]:
    """Cause, lots en attente et blocages à lever, ligne par ligne."""
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        return [(r.cause, r.cards, len(r.blockages)) for r in build_troubles(s, NOW).rows]


@pytest.mark.parametrize("base", ["/blocages", "/journee/soucis"])
def test_first_question_then_a_second_one(client: TestClient, base: str) -> None:
    page = client.get(base).text
    for cause in ("machine", "material", "instruction", "other"):
        assert f'href="{base}?souci={cause}"' in page
    assert "<select" not in page
    machines = client.get(f"{base}?souci=machine").text
    assert text("issue.which_machine") in machines and "Piqueuse 2" in machines
    # La finition n'a pas de machine notée : elle se déclare en entier, pas l'assemblage.
    ids = client.app_state.ids  # type: ignore[attr-defined]
    assert f'value="operation:{ids["FIN"]}"' in machines
    assert f'value="operation:{ids["ASM"]}"' not in machines
    orders = client.get(f"{base}?souci=material").text
    assert text("issue.which_order") in orders and 'value="order:1"' in orders
    assert text("issue.what") in client.get(f"{base}?souci=inconnu").text


def test_no_card_number_is_shown(client: TestClient) -> None:
    ids = client.app_state.ids  # type: ignore[attr-defined]
    assert _post(client, "/blocages", f"cause=material&target=card:{ids['ASM1']}") == 303
    page = client.get("/blocages").text
    assert text("lot.batch", number=1) in page and text("blockage.card", card=1) not in page


def test_whole_order_waits_then_starts_again_in_one_click(client: TestClient) -> None:
    ids = client.app_state.ids  # type: ignore[attr-defined]
    assert _post(client, "/blocages", f"cause=material&target=card:{ids['ASM1']}") == 303
    # Un lot déjà en attente n'empêche pas d'arrêter le reste de la commande.
    assert _post(client, "/blocages", "cause=material&target=order:1") == 303
    assert _troubles(client) == [("material", 2, 2)]
    assert text("issue.no_order") in client.get("/blocages?souci=material").text
    assert _post(client, "/blocages", "cause=material&target=order:1") == 422
    assert _post(client, "/blocages/regler", "blockage=1&blockage=2") == 303
    assert _troubles(client) == []


def test_machine_down_is_listed_even_when_another_one_works(client: TestClient) -> None:
    assert _post(client, "/journee/soucis", "cause=machine&target=machine:1") == 303
    assert _troubles(client) == [("machine", 0, 0)]
    page = client.get("/journee/soucis").text
    assert text("issue.other_machine", work="Assemblage") in page
    assert _post(client, "/blocages", "cause=machine&target=machine:2") == 303
    assert _troubles(client) == [("machine", 2, 0), ("machine", 2, 0)]
    assert _post(client, "/journee/soucis/regler", "machine=1") == 303
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        assert [m.down_since for m in s.query(Machine).order_by(Machine.id)] == [None, NOW]
        assert s.query(Blockage).count() == 0


@pytest.mark.parametrize("target", ["machine:9", "order:9", "card:999", "operation:9", "lot:1", ""])
def test_unknown_target_is_refused(client: TestClient, target: str) -> None:
    response = client.post("/blocages", content=f"cause=other&target={target}", headers=FORM)
    assert response.status_code == 422 and text("blockage.error.target") in response.text


def test_something_else_is_written_from_the_menu_too(client: TestClient) -> None:
    refused = client.post("/blocages/imprevu", content="text=", headers=FORM)
    assert refused.status_code == 422 and text("incident.error.empty") in refused.text
    response = client.post("/blocages/imprevu", content="text=Plus+de+fil", headers=FORM)
    assert response.headers["location"] == "/imprevus/1"
