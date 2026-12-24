"""Annuler la dernière saisie de pièces abîmées (décision du 13 décembre 2026), tant que la
retouche de ces pièces n'a pas commencé ; l'annulation est tracée, rien n'est effacé."""

from collections.abc import Iterator

import pytest
from markupsafe import escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from atelier.i18n import translate
from atelier.models import Defect, Event, ProductionOrder
from atelier.quality import DefectRefusedError, cancel_last_defects, last_defects
from atelier.rework import create_rework
from atelier.shipments import defect_totals
from atelier.variants import variant_name
from tests.test_delivery import M, Workshop
from tests.test_delivery_screens import FORM, Screen
from tests.test_quality import note
from tests.test_quality_screens import post

M_NAME = variant_name(M, "fr")


@pytest.fixture
def ws(session: Session) -> Workshop:
    workshop = Workshop(session)
    workshop.finish_variant(M)
    return workshop


def test_cancelling_brings_the_pieces_back(ws: Workshop) -> None:
    note(ws, M, rework=5, scrap=1)
    assert ws.ready() == {M: 6}
    cancel_last_defects(ws.s, ws.order, actor="owner")
    assert ws.ready() == {M: 12}
    assert defect_totals(ws.s, ws.order) == {}


def test_only_the_last_entry_is_cancelled(ws: Workshop) -> None:
    note(ws, M, rework=1)
    note(ws, M, scrap=2, ready=11)
    cancel_last_defects(ws.s, ws.order, actor="owner")
    total = defect_totals(ws.s, ws.order)[ws.variants[M]]
    assert (total.rework, total.scrap) == (1, 0)
    assert last_defects(ws.s, ws.order) is not None  # la première saisie reste annulable


def test_cancelling_is_traced_and_nothing_is_deleted(ws: Workshop) -> None:
    note(ws, M, rework=2)
    cancel_last_defects(ws.s, ws.order, actor="owner")
    rows = ws.s.scalars(select(Defect)).all()
    assert len(rows) == 1 and rows[0].cancelled_at is not None
    event = ws.s.scalars(select(Event).where(Event.kind == "order.defects_cancelled")).one()
    assert event.payload == {"lines": {str(ws.variants[M]): {"rework": 2, "scrap": 0}}}


def test_no_cancel_once_the_rework_card_exists(ws: Workshop) -> None:
    note(ws, M, rework=2)
    create_rework(
        ws.s,
        ws.order,
        ws.variants[M],
        quantity=2,
        waiting=2,
        operation_id=ws.order.steps[0].operation_id,
        estimated_minutes=10,
        actor="owner",
    )
    assert last_defects(ws.s, ws.order) is None
    with pytest.raises(DefectRefusedError) as err:
        cancel_last_defects(ws.s, ws.order, actor="owner")
    assert err.value.key == "quality.error.cannot_cancel"


def test_nothing_to_cancel(ws: Workshop) -> None:
    with pytest.raises(DefectRefusedError) as err:
        cancel_last_defects(ws.s, ws.order, actor="owner")
    assert err.value.key == "quality.error.cannot_cancel"


# Écran de l'ordre ----------------------------------------------------------------
@pytest.fixture
def screen() -> Iterator[Screen]:
    sc = Screen()
    with sc.client:
        yield sc


def test_order_screen_shows_the_last_entry_and_cancels_it(screen: Screen) -> None:
    assert post(screen, M, "2", "1").status_code == 303
    page = screen.client.get(f"/ordres/{screen.order_id}").text
    assert escape(translate("fr", "quality.last_entry")) in page
    assert escape(translate("fr", "quality.entry_line", sku=M_NAME, rework=2, scrap=1)) in page
    assert escape(translate("fr", "quality.cancel")) in page
    response = screen.client.post(
        f"/ordres/{screen.order_id}/pieces-abimees/annuler", content="", headers=FORM
    )
    assert response.status_code == 303
    page = screen.client.get(f"/ordres/{screen.order_id}").text
    assert escape(translate("fr", "quality.cancel")) not in page
    with screen.app.state.session_factory() as s:
        order = s.get(ProductionOrder, screen.order_id)
        assert defect_totals(s, order) == {}


def test_cancel_twice_is_explained(screen: Screen) -> None:
    post(screen, M, "2", "")
    url = f"/ordres/{screen.order_id}/pieces-abimees/annuler"
    screen.client.post(url, content="", headers=FORM)
    response = screen.client.post(url, content="", headers=FORM)
    assert response.status_code == 422
    assert escape(translate("fr", "quality.error.cannot_cancel")) in response.text
