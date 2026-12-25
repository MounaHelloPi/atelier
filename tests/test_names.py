"""Prénoms à la place des codes (ADR 0062)."""

import pytest
from sqlalchemy.orm import Session

from atelier.models import Worker
from atelier.names import codes_named, worker_names
from atelier.punching import SameNameError, create_worker


@pytest.fixture
def names(session: Session) -> dict[str, str]:
    """« Amina » deux fois : une base d'avant le contrôle à la création."""
    for code, first_name in (("C01", "Amina"), ("C02", "amina"), ("C03", "Marie-Hélène")):
        session.add(Worker(code=code, first_name=first_name))
    session.flush()
    return worker_names(session)


def test_the_code_only_shows_when_two_share_a_name(names: dict[str, str]) -> None:
    assert names == {"C01": "Amina (C01)", "C02": "amina (C02)", "C03": "Marie-Hélène"}


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("marie helene", ["C03"]),
        ("Amina", ["C01", "C02"]),
        ("Amina (C02)", ["C02"]),
        ("c03", ["C03"]),
        ("Marie", []),
        ("Zohra", []),
        (" ", []),
    ],
)
def test_who_a_name_can_mean(names: dict[str, str], text: str, codes: list[str]) -> None:
    assert codes_named(names, text) == codes


def test_a_second_worker_needs_another_name(session: Session) -> None:
    create_worker(session, "C01", "Zoé", actor="owner")
    with pytest.raises(SameNameError):
        create_worker(session, "C02", " zoe ", actor="owner")
    create_worker(session, "C02", "Zoé B.", actor="owner")
    assert worker_names(session) == {"C01": "Zoé", "C02": "Zoé B."}
