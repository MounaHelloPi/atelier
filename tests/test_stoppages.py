"""Vue d'ensemble des blocages (tâche 4.3) : déclarés, ou faute d'une ouvrière présente."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from atelier.blockages import open_blockage
from atelier.models import BlockageCause, Card, CardKind, CardStatus, PunchKind
from atelier.planning.service import set_skills
from atelier.punching import create_worker, find_worker, punch
from atelier.stoppages import Stoppage, build_stoppages
from tests.test_blockages import FORM, NOW, T0, _text, _workshop
from tests.test_blockages import client as client  # fixture partagée


@pytest.fixture
def ids(session: Session) -> dict[str, int]:
    """A1, présente, sait tout faire ; B2, absente, connaît la finition."""
    ids = _workshop(session)
    worker = create_worker(session, "B2", "Autresecret", actor="owner")
    set_skills(session, worker, {ids["FIN"]}, can_cut=False, actor="owner")
    return ids


def rows(session: Session) -> list[tuple[str, str | None, int]]:
    return [(s.cause, s.operation, s.cards) for s in build_stoppages(session, NOW).rows]


def only_knows(session: Session, code: str, *operation_ids: int) -> None:
    set_skills(
        session, find_worker(session, code), set(operation_ids), can_cut=False, actor="owner"
    )


def test_nothing_is_stopped_when_someone_present_can_work(
    session: Session, ids: dict[str, int]
) -> None:
    view = build_stoppages(session, NOW)
    assert view.rows == [] and view.nobody_present is False


def test_work_waiting_for_an_absent_worker(session: Session, ids: dict[str, int]) -> None:
    only_knows(session, "A1", ids["ASM"])
    assert rows(session) == [("absence", "Finition", 2)]
    punch(session, "B2", PunchKind.ARRIVAL, at=T0)
    assert rows(session) == []
    punch(session, "B2", PunchKind.EXIT, at=T0 + timedelta(minutes=5))
    assert rows(session) == [("absence", "Finition", 2)]  # sortie : pareil, sans motif


def test_operation_nobody_knows_is_not_an_absence(session: Session, ids: dict[str, int]) -> None:
    only_knows(session, "A1", ids["ASM"])
    only_knows(session, "B2", ids["ASM"])
    assert rows(session) == [("skill", "Finition", 2)]


def test_declared_blockage_counts_its_cards_and_orders(
    session: Session, ids: dict[str, int]
) -> None:
    b = open_blockage(
        session, BlockageCause.MACHINE, at=NOW, actor="owner", operation_id=ids["FIN"]
    )
    order_id = session.get(Card, ids["FIN1"]).order_id  # type: ignore[union-attr]
    assert build_stoppages(session, NOW).rows == [
        Stoppage(
            cause="machine",
            operation="Finition",
            card_id=None,
            cards=2,
            orders=(order_id,),
            blockage_id=b.id,
        )
    ]


def test_a_card_is_counted_under_one_cause_only(session: Session, ids: dict[str, int]) -> None:
    only_knows(session, "A1", ids["ASM"])
    open_blockage(session, BlockageCause.MATERIAL, at=NOW, actor="owner", card_id=ids["FIN1"])
    assert rows(session) == [("material", None, 1), ("absence", "Finition", 1)]
    open_blockage(session, BlockageCause.MACHINE, at=NOW, actor="owner", operation_id=ids["FIN"])
    assert rows(session) == [("material", None, 1), ("machine", "Finition", 1)]


def test_blockage_without_waiting_work_can_still_be_lifted(
    session: Session, ids: dict[str, int]
) -> None:
    for key in ("FIN1", "FIN2"):
        session.get(Card, ids[key]).status = CardStatus.DONE  # type: ignore[union-attr]
    open_blockage(session, BlockageCause.MACHINE, at=NOW, actor="owner", operation_id=ids["FIN"])
    assert rows(session) == [("machine", "Finition", 0)]


def test_card_in_progress_is_not_stopped(session: Session, ids: dict[str, int]) -> None:
    punch(session, "A1", PunchKind.CARD_START, at=T0, card_id=ids["FIN1"])
    only_knows(session, "A1", ids["ASM"])
    assert rows(session) == [("absence", "Finition", 1)]


def test_cutting_and_rework_wait_too(session: Session, ids: dict[str, int]) -> None:
    batch = session.get(Card, ids["FIN1"])
    assert batch is not None
    common = {"order": batch.order, "variant": batch.variant, "quantity": 2}
    session.add(Card(kind=CardKind.CUTTING, **common))
    session.add(
        Card(kind=CardKind.REWORK, operation=batch.operation, estimated_minutes=5, **common)
    )
    session.flush()
    only_knows(session, "A1", ids["ASM"])
    assert rows(session) == [("skill", None, 1), ("absence", "Finition", 3)]


def test_empty_workshop_is_said_once(session: Session, ids: dict[str, int]) -> None:
    """Avant les arrivées, tout serait « absence » : une seule phrase suffit."""
    punch(session, "A1", PunchKind.DEPARTURE, at=T0 + timedelta(minutes=5))
    view = build_stoppages(session, NOW)
    assert view.nobody_present is True and view.rows == []


def test_screen_shows_absence_without_any_name(client: TestClient) -> None:
    state = client.app_state  # type: ignore[attr-defined]
    with state.session_factory() as s:
        worker = create_worker(s, "B2", "Autresecret", actor="owner")
        set_skills(s, worker, {state.ids["FIN"]}, can_cut=False, actor="owner")
        only_knows(s, "A1", state.ids["ASM"])
        s.commit()
    page = client.get("/blocages").text
    assert _text("blockage.cause.absence") in page and "Finition" in page
    assert 'href="/ordres/1"' in page
    assert "/lever" not in page  # une absence ne se lève pas à la main
    for secret in ("Autresecret", "B2", "Prénomsecret", "A1"):
        assert secret not in page


def test_absence_cannot_be_declared(client: TestClient) -> None:
    body = f"target=operation:{client.app_state.ids['FIN']}&cause=absence"  # type: ignore[attr-defined]
    assert client.post("/blocages", content=body, headers=FORM).status_code == 422
