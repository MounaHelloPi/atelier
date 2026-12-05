import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.orm import Session

from atelier.events import AppendOnlyError, record_event
from atelier.models import Event


def _event(session: Session) -> Event:
    ev = record_event(session, kind="test", entity="order", entity_id=1, actor="owner")
    session.flush()
    return ev


def test_event_cannot_be_modified_through_orm(session: Session) -> None:
    ev = _event(session)
    ev.kind = "changed"
    with pytest.raises(AppendOnlyError):
        session.flush()


def test_event_cannot_be_deleted_through_orm(session: Session) -> None:
    ev = _event(session)
    session.delete(ev)
    with pytest.raises(AppendOnlyError):
        session.flush()


def test_bulk_update_and_delete_are_refused(session: Session) -> None:
    _event(session)
    with pytest.raises(AppendOnlyError):
        session.execute(update(Event).values(kind="x"))
    with pytest.raises(AppendOnlyError):
        session.execute(delete(Event))


def test_database_triggers_refuse_raw_sql(session: Session) -> None:
    _event(session)
    with pytest.raises(DatabaseError):
        session.execute(text("UPDATE event SET kind = 'x'"))
    with pytest.raises(DatabaseError):
        session.execute(text("DELETE FROM event"))
