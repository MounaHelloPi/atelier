"""Écran de l'ordre (tâche 4.2) : planifier une retouche, puis noter son résultat."""

from collections.abc import Iterator
from urllib.parse import urlencode

import pytest
from httpx import Response

from atelier.models import Card, CardKind, Operation, OrderStatus
from tests.test_delivery import L, M, Workshop
from tests.test_delivery_screens import FORM, Screen
from tests.test_quality_screens import has
from tests.test_quality_screens import post as post_defects


@pytest.fixture
def screen() -> Iterator[Screen]:
    sc = Screen()
    with sc.client:
        assert post_defects(sc, M, "3", "").status_code == 303
        yield sc


def create(screen: Screen, **changes: str) -> Response:
    with screen.app.state.session_factory() as s:
        fin = s.query(Operation).filter_by(code="FIN").one().id
        variant = next(
            c.variant_id for c in s.query(Card) if c.variant is not None and c.variant.sku == M
        )
    data = {
        "variant_id": str(variant),
        "waiting": "3",
        "quantity": "3",
        "operation_id": str(fin),
        "minutes": "20",
    } | changes
    return screen.client.post(
        f"/ordres/{screen.order_id}/retouches", content=urlencode(data), headers=FORM
    )


def finish(screen: Screen) -> int:
    """La carte est faite au pointage ; renvoie son numéro."""
    with screen.app.state.session_factory() as s:
        from sqlalchemy import func

        from atelier.models import Punch

        card = s.query(Card).filter_by(kind=CardKind.REWORK).one()
        ws = Workshop.__new__(Workshop)
        ws.s, ws.at = s, s.query(func.max(Punch.at)).scalar()
        ws.finish(card)
        s.commit()
        return card.id


def result(screen: Screen, card_id: int, sellable: str) -> Response:
    return screen.client.post(
        f"/ordres/{screen.order_id}/retouches/{card_id}",
        content=urlencode({"sellable": sellable}),
        headers=FORM,
    )


def test_whole_journey_from_damaged_pieces_to_stock(screen: Screen) -> None:
    screen.ship()
    assert screen.status() is OrderStatus.PARTIALLY_DELIVERED
    assert has(screen.page(), "order_status.partially_delivered")
    assert create(screen).status_code == 303
    page = screen.page()
    assert f'action="/ordres/{screen.order_id}/retouches"' not in page  # plus rien à planifier
    assert 'name="sellable"' not in page  # pas encore finie
    card_id = finish(screen)
    assert 'name="sellable"' in screen.page()
    assert result(screen, card_id, "2").status_code == 303
    page = screen.page()
    assert 'name="sellable"' not in page
    assert has(page, "quality.scrap_note", count=1)
    screen.ship()
    assert screen.shop.stock == {M: 11}
    screen.finish_variant(L)
    screen.ship()
    assert screen.status() is OrderStatus.DONE


@pytest.mark.parametrize(
    ("changes", "key"),
    [
        ({"quantity": "x"}, "rework.error.quantity"),
        ({"quantity": "4"}, "rework.error.quantity"),
        ({"operation_id": ""}, "rework.error.operation"),
        ({"minutes": ""}, "rework.error.minutes"),
        ({"waiting": "2"}, "rework.error.changed"),
    ],
)
def test_refused_card_is_explained_and_typed_values_are_kept(
    screen: Screen, changes: dict[str, str], key: str
) -> None:
    response = create(screen, **({"minutes": "47"} | changes))
    assert response.status_code == 422
    assert has(response.text, key)
    if changes.get("minutes") is None:
        assert 'value="47"' in response.text


def test_refused_result_is_explained(screen: Screen) -> None:
    create(screen)
    card_id = finish(screen)
    for typed in ("", "x", "4"):
        response = result(screen, card_id, typed)
        assert response.status_code == 422
        assert has(response.text, "rework.error.result")


def test_screen_never_says_who(screen: Screen) -> None:
    create(screen)
    finish(screen)
    page = screen.page()
    assert "W1" not in page and "Prénom" not in page


def test_card_of_another_kind_or_order_is_404(screen: Screen) -> None:
    with screen.app.state.session_factory() as s:
        batch = s.query(Card).filter_by(kind=CardKind.BATCH).first()
        assert batch is not None
        batch_id = batch.id
    assert result(screen, batch_id, "1").status_code == 404
    assert result(screen, 999, "1").status_code == 404


def test_the_decision_opens_on_the_rework_form(screen: Screen) -> None:
    screen.ship()  # tant que des pièces sont prêtes, l'accueil propose d'abord l'envoi
    home = screen.client.get("/").text
    assert f'href="/ordres/{screen.order_id}#retouches"' in home
    assert 'id="retouches"' in screen.client.get(f"/ordres/{screen.order_id}").text


def test_noted_result_is_confirmed(screen: Screen) -> None:
    create(screen)
    card_id = finish(screen)
    noted = result(screen, card_id, "1")
    page = screen.client.get(noted.headers["location"]).text
    with screen.app.state.session_factory() as s:
        quantity = s.get_one(Card, card_id).quantity
    said = {"sellable": 1, "scrap": quantity - 1}
    assert has(page, "rework.noted", **said) and not has(screen.page(), "rework.noted", **said)
