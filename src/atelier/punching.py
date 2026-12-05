"""Pointage par code (ADR 0015, tâche 1.4) et durées mesurées.

L'ouvrière tape son code : arrivée, départ, début et fin de lot. Les durées sont des
minutes réelles (horloge), sans correction. Le temps par pièce d'une opération reste
l'estimation de la fiche tant que moins de `min_batches` lots ont été mesurés, puis
devient la médiane des lots mesurés ; l'estimation reste toujours visible.
Sorties et retours : étape 2.

Les heures de pointage sont en heure locale de l'atelier (horloge du poste, `local_now`),
pour que l'écran affiche l'heure réelle et que le jour de présence soit le bon.
"""

import re
import statistics
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.cutting import on_card_started
from atelier.events import record_event
from atelier.models import (
    Card,
    CardKind,
    CardStatus,
    OrderStatus,
    Punch,
    PunchKind,
    Worker,
)
from atelier.states import transition_card

CODE_PATTERN = re.compile(r"^[A-Z0-9]{2,16}$")
STEP_1_KINDS = frozenset(
    {PunchKind.ARRIVAL, PunchKind.DEPARTURE, PunchKind.CARD_START, PunchKind.CARD_END}
)
_ORDER_OPEN = frozenset(
    {
        OrderStatus.LAUNCHED,
        OrderStatus.CUTTING,
        OrderStatus.IN_PRODUCTION,
        OrderStatus.PARTIALLY_DELIVERED,
    }
)


class UnknownWorkerError(LookupError):
    """Code inconnu ou ouvrière inactive : rien n'est enregistré."""


class PunchRefusedError(ValueError):
    """Pointage refusé ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class OperationTime:
    estimated_seconds_per_piece: int
    measured_seconds_per_piece: int | None
    batches_measured: int
    used_seconds_per_piece: int


def local_now() -> datetime:
    """Heure locale du poste, sans fuseau, à la seconde près."""
    return datetime.now().replace(microsecond=0)


def normalize_code(code: str) -> str:
    return code.strip().upper()


def create_worker(session: Session, code: str, first_name: str, *, actor: str) -> Worker:
    code, first_name = normalize_code(code), first_name.strip()
    if not CODE_PATTERN.match(code) or not first_name:
        raise ValueError("invalid worker")
    if session.query(Worker).filter_by(code=code).first() is not None:
        raise ValueError("duplicate worker code")
    worker = Worker(code=code, first_name=first_name)
    session.add(worker)
    session.flush()
    # Le journal ne garde que le code, jamais le prénom.
    record_event(
        session,
        kind="worker.created",
        entity="worker",
        entity_id=worker.id,
        actor=actor,
        payload={"code": code},
    )
    return worker


def find_worker(session: Session, code: str) -> Worker:
    worker = session.query(Worker).filter_by(code=normalize_code(code)).one_or_none()
    if worker is None or not worker.active:
        raise UnknownWorkerError(code)
    return worker


def _last_punch(session: Session, worker: Worker, kinds: frozenset[PunchKind]) -> Punch | None:
    return (
        session.query(Punch)
        .filter(Punch.worker_id == worker.id, Punch.kind.in_(kinds))
        .order_by(Punch.at.desc(), Punch.id.desc())
        .first()
    )


def is_present(session: Session, worker: Worker, at: datetime) -> bool:
    last = _last_punch(session, worker, frozenset({PunchKind.ARRIVAL, PunchKind.DEPARTURE}))
    return last is not None and last.kind is PunchKind.ARRIVAL and last.at.date() == at.date()


def current_card(session: Session, worker: Worker) -> Card | None:
    last = _last_punch(session, worker, frozenset({PunchKind.CARD_START, PunchKind.CARD_END}))
    if last is None or last.kind is not PunchKind.CARD_START or last.card_id is None:
        return None
    card = session.get(Card, last.card_id)
    return card if card is not None and card.status is CardStatus.IN_PROGRESS else None


def _started_by(session: Session, card: Card) -> int | None:
    last = (
        session.query(Punch)
        .filter(Punch.card_id == card.id, Punch.kind == PunchKind.CARD_START)
        .order_by(Punch.at.desc(), Punch.id.desc())
        .first()
    )
    return last.worker_id if last is not None else None


def punch(
    session: Session, code: str, kind: PunchKind, *, at: datetime, card_id: int | None = None
) -> Punch:
    """Enregistre un pointage après vérification ; lève une erreur sans rien écrire sinon."""
    worker = find_worker(session, code)
    if kind not in STEP_1_KINDS:
        raise PunchRefusedError("punch.error.kind")
    last = _last_punch(session, worker, frozenset(PunchKind))
    if last is not None and at < last.at:
        raise PunchRefusedError("punch.error.time")

    present = is_present(session, worker, at)
    running = current_card(session, worker)
    card: Card | None = None

    if kind is PunchKind.ARRIVAL:
        if present:
            raise PunchRefusedError("punch.error.already_present")
    elif kind is PunchKind.DEPARTURE:
        if not present:
            raise PunchRefusedError("punch.error.not_present")
        # ADR 0019 : le départ n'est jamais bloqué ; le lot en cours passe en pause,
        # son temps s'arrête ici et il reste à cette ouvrière.
        card = running
    else:
        card = session.get(Card, card_id) if card_id is not None else None
        if card is None:
            raise PunchRefusedError("punch.error.unknown_card")
        if kind is PunchKind.CARD_START:
            if not present:
                raise PunchRefusedError("punch.error.not_present")
            if running is not None:
                raise PunchRefusedError("punch.error.card_in_progress")
            if (
                card.status not in {CardStatus.TODO, CardStatus.PAUSED}
                or card.order.status not in _ORDER_OPEN
            ):
                raise PunchRefusedError("punch.error.card_not_available")
            if card.status is CardStatus.PAUSED and _started_by(session, card) != worker.id:
                # Reprise par une autre ouvrière : étape 2 (tâche 2.1).
                raise PunchRefusedError("punch.error.card_paused_other")
        elif card.status is not CardStatus.IN_PROGRESS or _started_by(session, card) != worker.id:
            raise PunchRefusedError("punch.error.card_not_yours")

    if card is not None:
        target = {
            PunchKind.CARD_START: CardStatus.IN_PROGRESS,
            PunchKind.CARD_END: CardStatus.DONE,
            PunchKind.DEPARTURE: CardStatus.PAUSED,
        }[kind]
        transition_card(session, card, target, actor=worker.code)
        if kind is PunchKind.CARD_START:
            on_card_started(session, card, actor=worker.code)
    p = Punch(worker_id=worker.id, kind=kind, at=at, card_id=card.id if card else None)
    session.add(p)
    session.flush()
    record_event(
        session,
        kind="punch.recorded",
        entity="punch",
        entity_id=p.id,
        actor=worker.code,
        payload={"kind": kind.value, "at": at.isoformat(), "card_id": p.card_id},
    )
    return p


def card_duration_seconds(session: Session, card: Card) -> int:
    """Somme des intervalles travaillés, en secondes réelles : chaque intervalle va d'un début
    de lot à sa fin, ou au départ qui a mis le lot en pause (la nuit n'est jamais comptée)."""
    punches = (
        session.query(Punch)
        .filter(
            Punch.card_id == card.id,
            Punch.kind.in_([PunchKind.CARD_START, PunchKind.CARD_END, PunchKind.DEPARTURE]),
        )
        .order_by(Punch.at, Punch.id)
        .all()
    )
    total, started = 0, None
    for p in punches:
        if p.kind is PunchKind.CARD_START:
            started = p.at
        elif started is not None:
            total += int((p.at - started).total_seconds())
            started = None
    return total


def operation_time(
    session: Session, operation_id: int, *, estimated_seconds_per_piece: int, min_batches: int
) -> OperationTime:
    """Temps par pièce : estimation, puis médiane des lots terminés dès `min_batches` lots."""
    if min_batches < 1:
        raise ValueError("min_batches must be >= 1")
    cards = (
        session.query(Card)
        .filter(
            Card.operation_id == operation_id,
            Card.kind == CardKind.BATCH,
            Card.status == CardStatus.DONE,
            Card.quantity > 0,
        )
        .all()
    )
    per_piece = [card_duration_seconds(session, c) / c.quantity for c in cards]
    measured = round(statistics.median(per_piece)) if len(per_piece) >= min_batches else None
    return OperationTime(
        estimated_seconds_per_piece=estimated_seconds_per_piece,
        measured_seconds_per_piece=measured,
        batches_measured=len(per_piece),
        used_seconds_per_piece=measured if measured is not None else estimated_seconds_per_piece,
    )
