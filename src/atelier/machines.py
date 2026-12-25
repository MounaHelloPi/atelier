"""Machines de l'atelier (tâches 8.8, 8.19 et 8.24, ADR 0043, 0056 et 0060).

L'ouvrière notée ici est l'habitude, reprise chaque jour ; la machine du jour est dans le plan.

Une panne arrête une opération seulement si aucune autre machine ne la fait. Une opération sans
machine notée n'est jamais arrêtée par ce calcul. Une panne qui libère l'ouvrière placée et ses
lots passe par `breakdowns.break_down`.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Machine, Operation, Skill, Worker
from atelier.names import contains_worker_name

MAX_NAME = 100


class MachineError(ValueError):
    """Saisie refusée ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def shown_name(session: Session, machine: Machine) -> str:
    """Nom que l'assistant peut lire : jamais un prénom d'ouvrière (ADR 0022)."""
    hidden = contains_worker_name(session, machine.name)
    return f"Machine n° {machine.id}" if hidden else machine.name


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


def set_down(
    session: Session, machine: Machine, *, at: datetime, actor: str, user: Worker | None = None
) -> None:
    """`user` : celle qui travaillait dessus. L'habitude reste notée pour la suite."""
    if machine.down_since is None:
        machine.down_since = at
        payload: dict[str, object] | None = {"worker": user.code} if user is not None else None
        _record(session, "machine.down", machine, actor, payload)


def set_running(session: Session, machine: Machine, *, actor: str) -> None:
    if machine.down_since is not None:
        machine.down_since = None
        _record(session, "machine.running", machine, actor)


def remove_machine(session: Session, machine: Machine, *, actor: str) -> None:
    """La machine n'est plus montrée ni comptée ; le journal garde son histoire."""
    if machine.active:
        machine.active = False
        free_machine(session, machine, actor=actor)
        _record(session, "machine.removed", machine, actor)


def knows_work(session: Session, worker: Worker, machine: Machine) -> bool:
    """Elle sait faire le travail de cette machine."""
    if machine.operation_id is None:
        return worker.can_cut
    known = session.query(Skill).filter_by(worker_id=worker.id, operation_id=machine.operation_id)
    return known.first() is not None


def machine_of(session: Session, worker: Worker) -> Machine | None:
    return session.query(Machine).filter_by(active=True, worker_id=worker.id).one_or_none()


def place_worker(
    session: Session,
    machine: Machine,
    worker: Worker | None,
    *,
    actor: str,
    even_down: bool = False,
) -> None:
    """Note qui travaille d'habitude sur la machine ; None : personne. Elle quitte son ancienne
    machine, et celle qui avait celle-ci n'en a plus. `even_down` : pour défaire un changement."""
    if worker is None:
        free_machine(session, machine, actor=actor)
        return
    if machine.worker_id == worker.id:
        return
    if not machine.active or (machine.down_since is not None and not even_down):
        raise MachineError("machine.error.down")
    if not worker.active:
        raise MachineError("machine.error.worker")
    if not knows_work(session, worker, machine):
        raise MachineError("machine.error.skill")
    if (before := machine_of(session, worker)) is not None:
        free_machine(session, before, actor=actor)
    free_machine(session, machine, actor=actor)
    machine.worker = worker
    _record(session, "machine.placed", machine, actor, {"worker": worker.code})


def free_machine(session: Session, machine: Machine, *, actor: str) -> None:
    if machine.worker is not None:
        code = machine.worker.code
        machine.worker = None
        _record(session, "machine.freed", machine, actor, {"worker": code})


def free_if_unskilled(session: Session, worker: Worker, *, actor: str) -> None:
    """Savoir-faire retiré : elle ne reste pas sur une machine dont elle ne fait plus le travail."""
    machine = machine_of(session, worker)
    if machine is not None and not knows_work(session, worker, machine):
        free_machine(session, machine, actor=actor)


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
