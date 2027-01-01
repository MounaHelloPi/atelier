"""Corriger le prénom d'une ouvrière, la retirer de l'atelier ou la reprendre (ADR 0068).

Retirée, elle reste en base : ses pointages comptent encore dans les durées, et d'anciens plans la
citent. Elle n'est plus dans l'équipe, son code ne pointe plus et son travail est à redonner.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.machines import free_machine, machine_of
from atelier.models import Card, CardStatus, Operation, PunchKind, Skill, Worker
from atelier.planning.service import current_plan, release_worker
from atelier.punching import (
    checked_first_name,
    current_card,
    is_present,
    punch,
    started_by,
)
from atelier.states import transition_card


def rename_worker(session: Session, worker: Worker, first_name: str, *, actor: str) -> None:
    """`SameNameError` : une autre ouvrière de l'équipe s'appelle déjà ainsi."""
    if first_name.strip() == worker.first_name:
        return  # même un prénom en double d'avant le contrôle
    worker.first_name = checked_first_name(session, first_name, but=worker)
    _record(session, "worker.renamed", worker, actor)


@dataclass(frozen=True)
class RetireEffects:
    """Ce que le retrait va changer, montré avant de confirmer."""

    present: bool
    running: bool  # un travail en cours, arrêté
    planned: int  # autres travaux prévus ou en pause, à redonner
    only_she_cuts: bool
    only_she_knows: tuple[str, ...]  # travaux que personne d'autre ne sait faire


def retire_effects(session: Session, worker: Worker, at: datetime) -> RetireEffects:
    running, plan = current_card(session, worker), current_plan(session)
    hers = {card.id for card in _paused(session, worker)}
    for a in plan.assignments if plan is not None else []:
        if a.worker_id == worker.id and a.card.status is not CardStatus.DONE:
            hers.add(a.card_id)
    others = session.query(Worker).filter(Worker.active.is_(True), Worker.id != worker.id)
    shared = session.query(Skill.operation_id).filter(
        Skill.worker_id.in_([other.id for other in others])
    )
    alone = (
        session.query(Operation)
        .join(Skill, Skill.operation_id == Operation.id)
        .filter(Skill.worker_id == worker.id, Operation.id.not_in(shared))
        .order_by(Operation.name)
    )
    return RetireEffects(
        present=is_present(session, worker, at),
        running=running is not None,
        planned=len(hers - {running.id if running is not None else None}),
        only_she_cuts=worker.can_cut and not any(other.can_cut for other in others),
        only_she_knows=tuple(operation.name for operation in alone),
    )


def retire_worker(
    session: Session,
    worker: Worker,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str = "fr",
) -> None:
    """Son travail commencé redevient à faire, elle est notée partie, sa machine est libre et ses
    cartes sortent des plans. Rien n'est effacé ni redonné tout seul. Sans effet si c'est fait."""
    if not worker.active:
        return
    if (running := current_card(session, worker)) is not None:
        punch(session, worker.code, PunchKind.CARD_STOP, at=at, card_id=running.id, actor=actor)
    for card in _paused(session, worker):
        transition_card(session, card, CardStatus.TODO, actor=actor)
    if is_present(session, worker, at):
        punch(session, worker.code, PunchKind.DEPARTURE, at=at, actor=actor)
    if (machine := machine_of(session, worker)) is not None:
        free_machine(session, machine, actor=actor)
    worker.active = False
    _record(session, "worker.retired", worker, actor)
    release_worker(session, worker, at=at, min_batches=min_batches, actor=actor, locale=locale)


def restore_worker(session: Session, worker: Worker, *, actor: str) -> None:
    """De retour dans l'équipe, avec son code et son savoir-faire. Sa machine d'habitude a pu être
    donnée : elle se choisit de nouveau. `SameNameError` : son prénom a été pris depuis."""
    if not worker.active:
        checked_first_name(session, worker.first_name, but=worker)
        worker.active = True
        _record(session, "worker.restored", worker, actor)


def _paused(session: Session, worker: Worker) -> list[Card]:
    paused = session.query(Card).filter_by(status=CardStatus.PAUSED).order_by(Card.id)
    return [card for card in paused if started_by(session, card) == worker.id]


def _record(session: Session, kind: str, worker: Worker, actor: str) -> None:
    """Le journal ne garde que le code, jamais le prénom."""
    session.flush()
    record_event(
        session,
        kind=kind,
        entity="worker",
        entity_id=worker.id,
        actor=actor,
        payload={"code": worker.code},
    )
