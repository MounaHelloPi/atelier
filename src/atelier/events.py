"""Journal d'événements en ajout seul (ADR 0016).

Deux protections : l'ORM refuse toute modification ou suppression d'un événement,
et des déclencheurs en base refusent les requêtes SQL directes.
"""

from typing import Any

from sqlalchemy import DDL, event
from sqlalchemy.orm import Session, UOWTransaction

from atelier.models import Event

APPEND_ONLY_TRIGGERS = [
    "CREATE TRIGGER event_no_update BEFORE UPDATE ON event "
    "BEGIN SELECT RAISE(ABORT, 'event is append-only'); END",
    "CREATE TRIGGER event_no_delete BEFORE DELETE ON event "
    "BEGIN SELECT RAISE(ABORT, 'event is append-only'); END",
]
# PostgreSQL : un déclencheur appelle une fonction ; il couvre aussi TRUNCATE.
POSTGRESQL_APPEND_ONLY = [
    "CREATE OR REPLACE FUNCTION event_append_only() RETURNS trigger LANGUAGE plpgsql AS "
    "$$ BEGIN RAISE EXCEPTION 'event is append-only'; END $$",
    "CREATE TRIGGER event_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON event "
    "FOR EACH STATEMENT EXECUTE FUNCTION event_append_only()",
]


class AppendOnlyError(RuntimeError):
    pass


def record_event(
    session: Session,
    *,
    kind: str,
    entity: str,
    entity_id: int,
    actor: str,
    payload: dict[str, Any] | None = None,
) -> Event:
    ev = Event(kind=kind, entity=entity, entity_id=entity_id, actor=actor, payload=payload or {})
    session.add(ev)
    return ev


@event.listens_for(Session, "before_flush")
def _refuse_changes(session: Session, _ctx: UOWTransaction, _instances: object) -> None:
    for obj in session.deleted:
        if isinstance(obj, Event):
            raise AppendOnlyError("event is append-only")
    for obj in session.dirty:
        if isinstance(obj, Event) and session.is_modified(obj):
            raise AppendOnlyError("event is append-only")


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk(state: Any) -> None:
    if (state.is_update or state.is_delete) and Event in {m.class_ for m in state.all_mappers}:
        raise AppendOnlyError("event is append-only")


for _sql in APPEND_ONLY_TRIGGERS:
    event.listen(Event.__table__, "after_create", DDL(_sql).execute_if(dialect="sqlite"))
for _sql in POSTGRESQL_APPEND_ONLY:
    event.listen(Event.__table__, "after_create", DDL(_sql).execute_if(dialect="postgresql"))
