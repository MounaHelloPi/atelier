"""Machines de l'atelier (tâche 8.8, ADR 0043).

Une panne arrête une opération seulement si aucune autre machine ne la fait. Une opération sans
machine notée n'est jamais arrêtée par ce calcul.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Machine, Operation

MAX_NAME = 100


class MachineError(ValueError):
    """Saisie refusée ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def machines(session: Session) -> list[Machine]:
    return session.query(Machine).filter_by(active=True).order_by(Machine.name, Machine.id).all()


def stopped_operations(session: Session) -> frozenset[int | None]:
    """Opérations dont toutes les machines sont en panne ; `None` est la coupe."""
    known = machines(session)
    running = {m.operation_id for m in known if m.down_since is None}
    return frozenset({m.operation_id for m in known} - running)


def add_machine(session: Session, name: str, operation_id: int | None, *, actor: str) -> Machine:
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME:
        raise MachineError("machine.error.name")
    if any(m.name.casefold() == name.casefold() for m in machines(session)):
        raise MachineError("machine.error.already")
    if operation_id is not None and session.get(Operation, operation_id) is None:
        raise MachineError("machine.error.operation")
    machine = Machine(name=name, operation_id=operation_id)
    session.add(machine)
    session.flush()
    payload = {"name": name, "operation_id": operation_id}
    _record(session, "machine.added", machine, actor, payload)
    return machine


def set_down(session: Session, machine: Machine, *, at: datetime, actor: str) -> None:
    if machine.down_since is None:
        machine.down_since = at
        _record(session, "machine.down", machine, actor)


def set_running(session: Session, machine: Machine, *, actor: str) -> None:
    if machine.down_since is not None:
        machine.down_since = None
        _record(session, "machine.running", machine, actor)


def remove_machine(session: Session, machine: Machine, *, actor: str) -> None:
    """La machine n'est plus montrée ni comptée ; le journal garde son histoire."""
    if machine.active:
        machine.active = False
        _record(session, "machine.removed", machine, actor)


def _record(
    session: Session,
    kind: str,
    machine: Machine,
    actor: str,
    payload: dict[str, object] | None = None,
) -> None:
    session.flush()
    record_event(
        session, kind=kind, entity="machine", entity_id=machine.id, actor=actor, payload=payload
    )
