"""Pointage par code (ADR 0015, tâche 1.4) et durées mesurées.

L'ouvrière tape son code : arrivée, sortie, retour, départ, début et fin de lot. Les durées sont des
minutes réelles (horloge), sans correction. Le temps par pièce d'une opération reste
l'estimation de la fiche tant que moins de `min_batches` lots ont été mesurés, puis
devient la médiane des lots mesurés ; l'estimation reste toujours visible.
Sortie en cours de journée (tâche 2.2, ADR 0021) : aucun motif, seule l'heure est gardée.
Le lot en cours passe en pause à la sortie et redémarre seul au retour s'il lui revient
encore. Pendant la sortie, l'ouvrière reste « présente » (arrivée sans départ) mais n'est pas
« disponible » : le plan la compte comme absente.

Reprise d'un lot en pause (tâche 2.1, ADR 0021) : sa titulaire le reprend toujours ; une autre
ouvrière seulement si la titulaire est absente et que le plan validé lui affecte le lot.

Les heures de pointage sont stockées en UTC ; le jour de présence est le jour de l'atelier
(`workshop_day`), et l'écran affiche l'heure de l'atelier (ADR 0020).
"""

import re
import statistics
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.orm import Query, Session

from atelier.clock import workshop_day
from atelier.cutting import on_card_started
from atelier.events import record_event
from atelier.models import (
    Assignment,
    Card,
    CardKind,
    CardStatus,
    CorrectionAction,
    OrderStatus,
    Plan,
    PlanStatus,
    Punch,
    PunchCorrection,
    PunchKind,
    Worker,
)
from atelier.names import fold_name
from atelier.states import transition_card

CODE_PATTERN = re.compile(r"^[A-Z0-9]{2,16}$")
MAX_FIRST_NAME = 100
_DAY_KINDS = frozenset({PunchKind.ARRIVAL, PunchKind.DEPARTURE, PunchKind.EXIT, PunchKind.RETURN})
# Intervalles travaillés sur un lot : ouverts par un début de lot ou un retour qui le reprend,
# fermés par une fin de lot, un arrêt (panne de sa machine), ou par un départ ou une sortie qui le
# met en pause.
_OPENS = frozenset({PunchKind.CARD_START, PunchKind.RETURN})
_CLOSES = frozenset({PunchKind.CARD_END, PunchKind.CARD_STOP, PunchKind.DEPARTURE, PunchKind.EXIT})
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


def normalize_code(code: str) -> str:
    return code.strip().upper()


class CodeTakenError(ValueError):
    """Ce code sert déjà à une autre ouvrière."""


class SameNameError(ValueError):
    """Une ouvrière de l'équipe porte déjà ce prénom : ni les écrans ni l'assistant ne les
    distingueraient."""


def checked_first_name(session: Session, first_name: str, *, but: Worker | None = None) -> str:
    """Le prénom sans espaces en trop. Celui d'une ouvrière retirée est libre (ADR 0068) ;
    `but` : celle qu'on corrige."""
    first_name = " ".join(first_name.split())
    if not first_name or len(first_name) > MAX_FIRST_NAME:
        raise ValueError("invalid first name")
    others = session.query(Worker).filter_by(active=True)
    if any(w is not but and fold_name(w.first_name) == fold_name(first_name) for w in others):
        raise SameNameError(first_name)
    return first_name


def create_worker(session: Session, code: str, first_name: str, *, actor: str) -> Worker:
    code = normalize_code(code)
    if not CODE_PATTERN.match(code):
        raise ValueError("invalid worker")
    if session.query(Worker).filter_by(code=code).first() is not None:
        raise CodeTakenError(code)
    worker = Worker(code=code, first_name=checked_first_name(session, first_name))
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


def cancelled_punch_ids() -> Select[tuple[int]]:
    """Pointages annulés par la propriétaire (tâche 2.4) : gardés en base, jamais comptés."""
    return select(PunchCorrection.punch_id).where(PunchCorrection.action == CorrectionAction.CANCEL)


def valid_punches(session: Session) -> Query[Punch]:
    """Pointages qui comptent : tous, sauf ceux annulés."""
    return session.query(Punch).filter(Punch.id.not_in(cancelled_punch_ids()))


def _last_punch(session: Session, worker: Worker, kinds: frozenset[PunchKind]) -> Punch | None:
    return (
        valid_punches(session)
        .filter(Punch.worker_id == worker.id, Punch.kind.in_(kinds))
        .order_by(Punch.at.desc(), Punch.id.desc())
        .first()
    )


def is_present(session: Session, worker: Worker, at: datetime) -> bool:
    last = _last_punch(session, worker, frozenset({PunchKind.ARRIVAL, PunchKind.DEPARTURE}))
    return (
        last is not None
        and last.kind is PunchKind.ARRIVAL
        and workshop_day(last.at) == workshop_day(at)
    )


def exit_in_progress(session: Session, worker: Worker, at: datetime) -> Punch | None:
    """Sortie du jour pas encore suivie d'un retour (ni d'un départ), ou None."""
    last = _last_punch(session, worker, _DAY_KINDS)
    if last is None or last.kind is not PunchKind.EXIT or workshop_day(last.at) != workshop_day(at):
        return None
    return last


def is_available(session: Session, worker: Worker, at: datetime) -> bool:
    """Présente et pas sortie : ce que le plan appelle « présente »."""
    return is_present(session, worker, at) and exit_in_progress(session, worker, at) is None


def current_card(session: Session, worker: Worker) -> Card | None:
    kinds = frozenset({PunchKind.CARD_START, PunchKind.CARD_END, PunchKind.CARD_STOP})
    last = _last_punch(session, worker, kinds)
    if last is None or last.kind is not PunchKind.CARD_START or last.card_id is None:
        return None
    card = session.get(Card, last.card_id)
    return card if card is not None and card.status is CardStatus.IN_PROGRESS else None


def started_by(session: Session, card: Card) -> int | None:
    last = (
        valid_punches(session)
        .filter(Punch.card_id == card.id, Punch.kind == PunchKind.CARD_START)
        .order_by(Punch.at.desc(), Punch.id.desc())
        .first()
    )
    return last.worker_id if last is not None else None


def _validated_assignee(session: Session, card: Card) -> int | None:
    """Ouvrière à qui le plan validé affecte la carte (identifiant), ou None."""
    assignment = (
        session.query(Assignment)
        .join(Plan, Assignment.plan_id == Plan.id)
        .filter(Plan.status == PlanStatus.VALIDATED, Assignment.card_id == card.id)
        .first()
    )
    return assignment.worker_id if assignment is not None else None


def can_resume(session: Session, card: Card, worker: Worker, at: datetime) -> bool:
    """Un lot en pause est repris par sa titulaire ; par une autre ouvrière seulement si la
    titulaire est absente ou sortie et que le plan validé lui affecte le lot (ADR 0021)."""
    holder_id = started_by(session, card)
    if holder_id is None or holder_id == worker.id:
        return True
    holder = session.get(Worker, holder_id)
    if holder is not None and is_available(session, holder, at):
        return False
    return _validated_assignee(session, card) == worker.id


def _card_to_resume(session: Session, exit_punch: Punch, worker: Worker) -> Card | None:
    """Au retour : le lot mis en pause par la sortie, s'il lui revient encore (personne ne l'a
    repris, et le plan validé ne le donne pas à une autre)."""
    if exit_punch.card_id is None:
        return None
    card = session.get(Card, exit_punch.card_id)
    if card is None or card.status is not CardStatus.PAUSED:
        return None
    if started_by(session, card) != worker.id:
        return None
    if _validated_assignee(session, card) not in {None, worker.id}:
        return None
    return card


def can_start(session: Session, card: Card, worker: Worker, at: datetime) -> bool:
    """Carte libre, ou en pause et qu'elle peut reprendre."""
    if card.order.status not in _ORDER_OPEN or card.order.suspended_at is not None:
        return False
    if card.status is CardStatus.PAUSED:
        return can_resume(session, card, worker, at)
    return card.status is CardStatus.TODO


def punch(
    session: Session,
    code: str,
    kind: PunchKind,
    *,
    at: datetime,
    card_id: int | None = None,
    actor: str | None = None,
) -> Punch:
    """Enregistre un pointage après vérification ; lève une erreur sans rien écrire sinon.
    `actor` : qui le saisit, si ce n'est pas l'ouvrière elle-même (`corrections.set_presence`)."""
    worker = find_worker(session, code)
    actor = actor or worker.code
    last = _last_punch(session, worker, frozenset(PunchKind))
    if last is not None and at < last.at:
        raise PunchRefusedError("punch.error.time")

    present = is_present(session, worker, at)
    out = exit_in_progress(session, worker, at)
    running = current_card(session, worker)
    card: Card | None = None

    if kind is PunchKind.ARRIVAL:
        if present:
            raise PunchRefusedError("punch.error.already_present")
    elif kind is PunchKind.DEPARTURE:
        if not present:
            raise PunchRefusedError("punch.error.not_present")
        # ADR 0019 : le départ n'est jamais bloqué ; le lot en cours passe en pause,
        # son temps s'arrête ici et il reste à cette ouvrière. Pendant une sortie, le lot
        # est déjà en pause : `running` est vide.
        card = running
    elif kind is PunchKind.EXIT:
        if not present:
            raise PunchRefusedError("punch.error.not_present")
        if out is not None:
            raise PunchRefusedError("punch.error.already_out")
        card = running
    elif kind is PunchKind.RETURN:
        if out is None:
            raise PunchRefusedError("punch.error.not_out")
        card = _card_to_resume(session, out, worker)
    else:
        card = session.get(Card, card_id) if card_id is not None else None
        if card is None:
            raise PunchRefusedError("punch.error.unknown_card")
        if kind is PunchKind.CARD_START:
            if not present:
                raise PunchRefusedError("punch.error.not_present")
            if out is not None:
                raise PunchRefusedError("punch.error.out")
            if running is not None:
                raise PunchRefusedError("punch.error.card_in_progress")
            if (
                card.status not in {CardStatus.TODO, CardStatus.PAUSED}
                or card.order.status not in _ORDER_OPEN
            ):
                raise PunchRefusedError("punch.error.card_not_available")
            if card.order.suspended_at is not None:
                raise PunchRefusedError("punch.error.order_suspended")
            if card.status is CardStatus.PAUSED and not can_resume(session, card, worker, at):
                raise PunchRefusedError("punch.error.card_paused_other")
        elif card.status is not CardStatus.IN_PROGRESS or started_by(session, card) != worker.id:
            raise PunchRefusedError("punch.error.card_not_yours")

    if card is not None:
        target = {
            PunchKind.CARD_START: CardStatus.IN_PROGRESS,
            PunchKind.CARD_END: CardStatus.DONE,
            PunchKind.CARD_STOP: CardStatus.PAUSED,
            PunchKind.DEPARTURE: CardStatus.PAUSED,
            PunchKind.EXIT: CardStatus.PAUSED,
            PunchKind.RETURN: CardStatus.IN_PROGRESS,
        }[kind]
        transition_card(session, card, target, actor=actor)
        if kind is PunchKind.CARD_START:
            on_card_started(session, card, actor=actor)
        elif kind is PunchKind.CARD_STOP:
            transition_card(session, card, CardStatus.TODO, actor=actor)
    p = Punch(worker_id=worker.id, kind=kind, at=at, card_id=card.id if card else None)
    session.add(p)
    session.flush()
    record_event(
        session,
        kind="punch.recorded",
        entity="punch",
        entity_id=p.id,
        actor=actor,
        payload={"kind": kind.value, "at": at.isoformat(), "card_id": p.card_id},
    )
    return p


@dataclass(frozen=True)
class WorkedTime:
    seconds: int
    complete: bool  # faux : une partie du travail n'a pas de durée connue (départ oublié)


def worked_time(session: Session, card: Card, *, until: datetime | None = None) -> WorkedTime:
    """Somme des intervalles travaillés, en secondes réelles : chaque intervalle va d'un début
    de lot (ou d'un retour qui le reprend) à sa fin, à son arrêt, ou au départ ou à la sortie
    qui l'a mis en pause. La nuit et le temps de sortie ne sont jamais comptés.

    Un intervalle qui finit un autre jour que celui où il commence cache un départ oublié : sa durée
    n'est pas connue, il n'est pas compté et le temps est incomplet (ADR 0071).
    `until` : compte aussi le travail en cours jusqu'à cette heure."""
    punches = (
        valid_punches(session)
        .filter(Punch.card_id == card.id, Punch.kind.in_(_OPENS | _CLOSES))
        .order_by(Punch.at, Punch.id)
        .all()
    )
    spans: list[tuple[datetime, datetime]] = []
    started = None
    for p in punches:
        if p.kind in _OPENS:
            started = p.at
        elif started is not None:
            spans.append((started, p.at))
            started = None
    if started is not None and until is not None and started <= until:
        spans.append((started, until))
    known = [(a, b) for a, b in spans if workshop_day(a) == workshop_day(b)]
    return WorkedTime(
        seconds=sum(int((b - a).total_seconds()) for a, b in known),
        complete=len(known) == len(spans),
    )


def card_duration_seconds(session: Session, card: Card, *, until: datetime | None = None) -> int:
    return worked_time(session, card, until=until).seconds


def operation_time(
    session: Session, operation_id: int, *, estimated_seconds_per_piece: int, min_batches: int
) -> OperationTime:
    """Temps par pièce : estimation, puis médiane des lots terminés dès `min_batches` lots. Un lot
    dont le temps est incomplet n'est pas mesuré (ADR 0071)."""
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
    times = [(worked_time(session, c), c.quantity) for c in cards]
    per_piece = [time.seconds / quantity for time, quantity in times if time.complete]
    measured = round(statistics.median(per_piece)) if len(per_piece) >= min_batches else None
    return OperationTime(
        estimated_seconds_per_piece=estimated_seconds_per_piece,
        measured_seconds_per_piece=measured,
        batches_measured=len(per_piece),
        used_seconds_per_piece=measured if measured is not None else estimated_seconds_per_piece,
    )
