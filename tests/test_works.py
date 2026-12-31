"""Travaux proposés dès le premier jour (tâche 8.16) : aucune liste vide dans un atelier neuf."""

import re

import pytest
from fastapi.testclient import TestClient

from atelier.i18n import translate
from atelier.models import Machine, Operation, Skill, TechSheet
from atelier.works import USUAL
from tests.test_day_screens import client, go, post, says, script

__all__ = ["client", "script"]  # fixtures
NAMES = [translate("fr", key) for key in USUAL]


@pytest.mark.parametrize("url", ["/ouvrieres", "/machines"])
def test_new_workshop_offers_the_usual_works(client: TestClient, url: str) -> None:
    page = client.get(url).text
    assert all(f'value="{key}"' in page for key in USUAL)
    with client.factory() as s:  # type: ignore[attr-defined]
        assert s.query(Operation).count() == 0  # proposer n'enregistre rien


def test_new_article_asks_its_name_then_its_works(client: TestClient) -> None:
    sheet = go(client, "/articles", ("name", "Veste"))
    page = client.get(sheet).text
    assert says(page, "works.title", article="Veste") and "<select" not in page
    assert [page.index(f">{name}<") for name in NAMES] == sorted(
        page.index(f">{name}<") for name in NAMES
    )
    fields = []
    for key, minutes in zip(USUAL, ("15", "", "0", "7,5"), strict=True):
        fields += [("operation_id", key), ("new_operation", ""), ("minutes", minutes)]
    fields += [("operation_id", ""), ("new_operation", "Repassage"), ("minutes", "2")]
    ready = go(client, sheet, ("instructions", ""), *fields)
    assert says(client.get(ready).text, "articles.ready", article="Veste")
    with client.factory() as s:  # type: ignore[attr-defined]
        steps = [
            (x.operation.name, x.estimated_seconds_per_piece)
            for x in s.query(TechSheet).one().steps
        ]
        assert steps == [("Assemblage", 900), ("Finition", 450), ("Repassage", 120)]
        assert s.query(Operation).count() == 3
    page = client.get(sheet).text  # la fiche, désormais remplie, propose aussi les autres
    assert "<select" in page and 'value="work.embroidery"' in page and "Repassage" in page


def test_refused_works_keep_the_minutes(client: TestClient) -> None:
    sheet = go(client, "/articles", ("name", "Veste"))
    answer = post(
        client, sheet, ("operation_id", USUAL[0]), ("new_operation", ""), ("minutes", "vite")
    )
    assert answer.status_code == 422 and 'value="vite"' in answer.text


def test_a_usual_work_is_recorded_once(client: TestClient) -> None:
    worker = [("code", "C01"), ("first_name", "Fictive"), ("operation_id", USUAL[2])]
    go(client, "/ouvrieres", *worker)
    go(client, "/machines", ("name", "Brodeuse"), ("operation", USUAL[2]))
    with client.factory() as s:  # type: ignore[attr-defined]
        op = s.query(Operation).one()
        assert s.query(Skill).one().operation_id == s.query(Machine).one().operation_id == op.id
    page = client.get("/ouvrieres").text
    assert re.search(rf'value="{op.id}" checked', page) and f'value="{USUAL[2]}"' not in page


@pytest.mark.parametrize("value", ["work.unknown", "99", "x"])
def test_a_work_outside_the_list_is_refused(client: TestClient, value: str) -> None:
    answer = post(client, "/machines", ("name", "Machine"), ("operation", value))
    assert answer.status_code == 422


def test_a_comma_separates_two_works(client: TestClient) -> None:
    worker = [("code", "C01"), ("first_name", "Fictive"), ("new_operation", "Repassage, Boutons")]
    go(client, "/ouvrieres", *worker)
    with client.factory() as s:  # type: ignore[attr-defined]
        assert [op.name for op in s.query(Operation).order_by(Operation.id)] == [
            "Repassage",
            "Boutons",
        ]
        assert s.query(Skill).count() == 2
    sheet = go(client, "/articles", ("name", "Veste"))
    two = [("operation_id", ""), ("new_operation", "Lavage, Pliage"), ("minutes", "3")]
    answer = post(client, sheet, *two)
    assert answer.status_code == 422 and says(answer.text, "day.error.one_work")
