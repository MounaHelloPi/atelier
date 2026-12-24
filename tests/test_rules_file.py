"""Règles de planification dans un fichier du dépôt, versionnées en base (ADR 0037)."""

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from atelier.models import Event, PlanningRules
from atelier.planning import service
from atelier.planning.service import DEFAULT_RULES, RULES_FILE, active_rules


def test_rules_live_in_a_file_of_the_repository() -> None:
    assert RULES_FILE.name == "regles.txt"
    assert RULES_FILE.read_text(encoding="utf-8").strip() == DEFAULT_RULES
    assert DEFAULT_RULES.startswith("1. Commande urgente d'abord.")


def test_first_use_records_version_one(session: Session) -> None:
    rules = active_rules(session, actor="owner")
    assert (rules.version, rules.text) == (1, DEFAULT_RULES)
    again = active_rules(session, actor="owner")
    assert again.id == rules.id and session.query(PlanningRules).count() == 1


def test_changed_file_activates_a_new_traced_version(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = active_rules(session, actor="owner")
    monkeypatch.setattr(service, "DEFAULT_RULES", DEFAULT_RULES + "\n6. Une règle de plus.")
    second = active_rules(session, actor="owner")
    assert second.version == 2 and second.text.endswith("Une règle de plus.")
    assert not first.active and second.active
    assert session.query(PlanningRules).filter_by(active=True).count() == 1
    event = session.query(Event).filter_by(kind="rules.activated").order_by(Event.id.desc()).first()
    assert event is not None and event.payload == {"version": 2, "previous_version": 1}
    # Même texte aux espaces près : aucune nouvelle version.
    monkeypatch.setattr(service, "DEFAULT_RULES", "  " + second.text + "\n")
    assert active_rules(session, actor="owner").version == 2


def test_rules_file_is_shipped_with_the_package() -> None:
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    assert "planning/regles.txt" in pyproject.read_text(encoding="utf-8")
