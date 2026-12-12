"""Tâche 2.3 : imprévus en texte libre, reformulés par l'agent, puis plan proposé."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from atelier.models import Event, Incident, IncidentStatus, Plan, PlanStatus, PunchKind, Worker
from atelier.names import contains_worker_name
from atelier.planning.incidents import (
    IncidentError,
    NameInTextError,
    answer_and_plan,
    incomplete_days,
    mark_day_incomplete,
    read_incident,
    replay_reading,
    report_incident,
)
from atelier.punching import create_worker, punch
from tests.fake_anthropic import FakeClient, Response, connection_error, reading, submit, tool_use

T0 = datetime(2027, 1, 4, 8, 0)
KW = {"model": "claude-sonnet-5-5", "max_steps": 4, "min_batches": 5}


@pytest.fixture
def workers(session: Session) -> None:
    for code, name in (("A1", "Amel"), ("B2", "Marie-Claire"), ("C3", "Hédia")):
        create_worker(session, code, name, actor="owner")
        punch(session, code, PunchKind.ARRIVAL, at=T0)


def _reading(questions: list[str] | None = None) -> Response:
    payload = {
        "reformulation": "La machine à surjeter est en panne depuis 9 h.",
        "questions": questions if questions is not None else ["Combien de temps durera la panne ?"],
    }
    return Response(content=[tool_use("submit_incident", payload)])


# Prénoms ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "amel est malade",
        "AMEL est malade",
        "Hedia part plus tôt",  # sans accent
        "Marie-Claire et A1 échangent leurs lots",
        "marie claire absente",
    ],
)
def test_worker_first_name_is_detected(session: Session, workers: None, text: str) -> None:
    assert contains_worker_name(session, text)


@pytest.mark.parametrize("text", ["A1 est malade", "Panne de la surjeteuse", "Marie absente"])
def test_text_without_first_name_passes(session: Session, workers: None, text: str) -> None:
    assert not contains_worker_name(session, text)


def test_first_name_blocks_the_report_and_nothing_is_written(
    session: Session, workers: None
) -> None:
    before = session.query(Event).count()
    with pytest.raises(NameInTextError):
        report_incident(session, "Amel est malade", at=T0, day_incomplete=False, actor="owner")
    assert session.query(Incident).count() == 0
    assert session.query(Event).count() == before


def test_empty_text_is_refused(session: Session, workers: None) -> None:
    with pytest.raises(IncidentError):
        report_incident(session, "   ", at=T0, day_incomplete=False, actor="owner")


# Lecture par l'agent ------------------------------------------------------------------
def test_reading_is_traced_and_replayable(session: Session, workers: None) -> None:
    incident = report_incident(
        session, "La surjeteuse ne marche plus", at=T0, day_incomplete=False, actor="owner"
    )
    client = FakeClient(reading(), _reading())
    read_incident(session, client, incident, at=T0, **KW)
    assert incident.status is IncidentStatus.READ
    assert incident.reformulation == "La machine à surjeter est en panne depuis 9 h."
    assert incident.questions == ["Combien de temps durera la panne ?"]
    sent = client.messages.sent_text()
    assert "La surjeteuse ne marche plus" in sent
    for name in ("Amel", "Marie-Claire", "Hédia"):
        assert name not in sent
    event = session.get(Event, incident.reading_event_id)
    assert event is not None and event.kind == "incident.read"
    assert event.payload["input_tokens"] == 200
    assert replay_reading(session, event.id).reformulation == incident.reformulation


def test_model_down_keeps_the_incident_to_read_again(session: Session, workers: None) -> None:
    incident = report_incident(session, "Coupure", at=T0, day_incomplete=False, actor="owner")
    result = read_incident(session, FakeClient(connection_error()), incident, at=T0, **KW)
    assert result == "unavailable"
    assert incident.status is IncidentStatus.REPORTED
    read_incident(session, FakeClient(_reading([])), incident, at=T0, **KW)
    assert incident.status is IncidentStatus.READ and incident.questions == []


# Réponse et plan -----------------------------------------------------------------------
def test_answer_then_plan_with_the_incident_in_the_request(session: Session, workers: None) -> None:
    incident = report_incident(session, "Surjeteuse", at=T0, day_incomplete=False, actor="owner")
    read_incident(session, FakeClient(_reading()), incident, at=T0, **KW)
    client = FakeClient(submit([]))
    decision = answer_and_plan(
        session, client, incident, "Toute la journée", at=T0, actor="owner", **KW
    )
    assert decision.plan is not None and decision.plan.status is PlanStatus.PROPOSED
    first = client.messages.calls[0]["messages"][0]["content"]
    assert "La machine à surjeter est en panne depuis 9 h." in first
    assert "Toute la journée" in first
    assert incident.status is IncidentStatus.PLANNED and incident.answer == "Toute la journée"
    event = session.get(Event, decision.event_id)
    assert event is not None and event.payload["incident_id"] == incident.id


def test_only_one_answer_per_incident(session: Session, workers: None) -> None:
    incident = report_incident(session, "Surjeteuse", at=T0, day_incomplete=False, actor="owner")
    read_incident(session, FakeClient(_reading()), incident, at=T0, **KW)
    answer_and_plan(session, FakeClient(submit([])), incident, "Oui", at=T0, actor="owner", **KW)
    with pytest.raises(IncidentError):
        answer_and_plan(
            session, FakeClient(submit([])), incident, "Non", at=T0, actor="owner", **KW
        )


def test_answer_needed_when_the_agent_asks(session: Session, workers: None) -> None:
    incident = report_incident(session, "Surjeteuse", at=T0, day_incomplete=False, actor="owner")
    read_incident(session, FakeClient(_reading()), incident, at=T0, **KW)
    with pytest.raises(IncidentError):
        answer_and_plan(session, FakeClient(submit([])), incident, " ", at=T0, actor="owner", **KW)
    # Sans question, pas de réponse à donner.
    other = report_incident(session, "Coupure", at=T0, day_incomplete=False, actor="owner")
    read_incident(session, FakeClient(_reading([])), other, at=T0, **KW)
    decision = answer_and_plan(
        session, FakeClient(submit([])), other, "", at=T0, actor="owner", **KW
    )
    assert decision.plan is not None


def test_plan_needs_a_reading_first(session: Session, workers: None) -> None:
    incident = report_incident(session, "Coupure", at=T0, day_incomplete=False, actor="owner")
    with pytest.raises(IncidentError):
        answer_and_plan(session, FakeClient(submit([])), incident, "x", at=T0, actor="owner", **KW)


def test_first_name_in_the_answer_blocks_the_plan(session: Session, workers: None) -> None:
    incident = report_incident(session, "Surjeteuse", at=T0, day_incomplete=False, actor="owner")
    read_incident(session, FakeClient(_reading()), incident, at=T0, **KW)
    client = FakeClient(submit([]))
    with pytest.raises(NameInTextError):
        answer_and_plan(session, client, incident, "Amel la répare", at=T0, actor="owner", **KW)
    assert client.messages.calls == []
    assert incident.answer is None


def test_plan_from_an_incident_is_still_checked(session: Session, workers: None) -> None:
    incident = report_incident(session, "Surjeteuse", at=T0, day_incomplete=False, actor="owner")
    read_incident(session, FakeClient(_reading([])), incident, at=T0, **KW)
    # Carte inconnue : le vérificateur refuse, aucun plan enregistré.
    decision = answer_and_plan(
        session, FakeClient(submit([(999, "A1", 0)])), incident, "", at=T0, actor="owner", **KW
    )
    assert decision.plan is None and decision.violations
    assert session.query(Plan).count() == 0


# Journée à compléter -------------------------------------------------------------------
def test_day_to_complete(session: Session, workers: None) -> None:
    report_incident(session, "Coupure", at=T0, day_incomplete=True, actor="owner")
    later = report_incident(
        session, "Retard de livraison", at=T0 + timedelta(days=1), day_incomplete=False, actor="o"
    )
    assert incomplete_days(session) == [date(2027, 1, 4)]
    mark_day_incomplete(session, later, actor="owner")
    assert incomplete_days(session) == [date(2027, 1, 4), date(2027, 1, 5)]
    assert session.query(Event).filter_by(kind="incident.day_incomplete").count() == 2


def test_no_first_name_anywhere_in_the_journal(session: Session, workers: None) -> None:
    incident = report_incident(session, "Surjeteuse", at=T0, day_incomplete=True, actor="owner")
    read_incident(session, FakeClient(_reading()), incident, at=T0, **KW)
    answer_and_plan(session, FakeClient(submit([])), incident, "Oui", at=T0, actor="owner", **KW)
    names = [w.first_name for w in session.query(Worker)]
    for event in session.query(Event):
        for name in names:
            assert name not in str(event.payload), (event.kind, name)
