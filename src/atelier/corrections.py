"""Correction des pointages par la propriétaire (tâche 2.4, ADR 0023).

Un pointage n'est jamais modifié ni supprimé. Corriger, c'est :
- **ajouter** un pointage oublié (arrivée, départ, début ou fin de lot), à une heure passée ;
- **annuler** un pointage erroné : il reste en base et dans l'historique, mais ne compte plus.
Chaque correction porte un motif obligatoire, sans prénom (ADR 0022), et est tracée. Les
durées et la médiane se recalculent seules : elles sont toujours calculées à partir des
pointages valides. L'agent n'a aucun outil pour corriger.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from atelier.cutting import on_card_started
from atelier.events import record_event
from atelier.models import (
    Card,
    CardStatus,
    CorrectionAction,
    Punch,
    PunchCorrection,
    PunchKind,
    Worker,
)
from atelier.names import contains_worker_name
from atelier.punching import (
    PunchRefusedError,
    UnknownWorkerError,
    current_card,
    exit_in_progress,
    find_worker,
    punch,
    started_by,
    valid_punches,
)
from atelier.states import transition_card

ADDABLE = (PunchKind.ARRIVAL, PunchKind.DEPARTURE, PunchKind.CARD_START, PunchKind.CARD_END)
MAX_REASON = 500
# Pointage qui se défait : état où il a laissé la carte, état où elle revient.
_REVERSIBLE = {
    PunchKind.DEPARTURE: (CardStatus.PAUSED, CardStatus.IN_PROGRESS),
    PunchKind.EXIT: (CardStatus.PAUSED, CardStatus.IN_PROGRESS),
    PunchKind.RETURN: (CardStatus.IN_PROGRESS, CardStatus.PAUSED),
    PunchKind.CARD_STOP: (CardStatus.TODO, CardStatus.IN_PROGRESS),
}


class CorrectionError(ValueError):
    """Correction refusée ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def _reason(session: Session, reason: str) -> str:
    reason = reason.strip()
    if not reason or len(reason) > MAX_REASON:
        raise CorrectionError("correction.error.reason")
    if contains_worker_name(session, reason):
        raise CorrectionError("correction.error.name")
    return reason


def _last_start(session: Session, card: Card) -> datetime | None:
    # Heure du dernier début valide de la carte (le pointage le plus récent par heure).
    p = (
        valid_punches(session)
        .filter(Punch.card_id == card.id, Punch.kind == PunchKind.CARD_START)
        .order_by(Punch.at.desc(), Punch.id.desc())
        .first()
    )
    return p.at if p is not None else None


def _trace(session: Session, p: Punch, action: CorrectionAction, reason: str, actor: str) -> None:
    session.add(PunchCorrection(punch_id=p.id, action=action, reason=reason, actor=actor))
    session.flush()
    record_event(
        session,
        kind="punch.corrected",
        entity="punch",
        entity_id=p.id,
        actor=actor,
        payload={
            "action": action.value,
            "kind": p.kind.value,
            "at": p.at.isoformat(),
            "card_id": p.card_id,
            "reason": reason,
        },
    )


def add_punch(
    session: Session,
    code: str,
    kind: PunchKind,
    *,
    at: datetime,
    now: datetime,
    reason: str,
    actor: str,
    card_id: int | None = None,
) -> Punch:
    """Ajoute un pointage oublié, à une heure passée ; ses effets sur la carte sont appliqués."""
    reason = _reason(session, reason)
    try:
        worker = find_worker(session, code)
    except UnknownWorkerError as exc:
        raise CorrectionError("correction.error.worker") from exc
    if kind not in ADDABLE:
        raise CorrectionError("correction.error.kind")
    if at > now:
        raise CorrectionError("correction.error.future")

    card: Card | None = None
    target: CardStatus | None = None
    if kind is PunchKind.DEPARTURE:
        # Départ oublié : la carte encore en cours, commencée avant cette heure, passe en pause.
        running = current_card(session, worker)
        start = _last_start(session, running) if running is not None else None
        if running is not None and start is not None and start < at:
            card, target = running, CardStatus.PAUSED
    elif kind in {PunchKind.CARD_START, PunchKind.CARD_END}:
        card = session.get(Card, card_id) if card_id is not None else None
        if card is None:
            raise CorrectionError("correction.error.card")
        if kind is PunchKind.CARD_START:
            resumable = card.status is CardStatus.PAUSED and started_by(session, card) == worker.id
            if not (card.status is CardStatus.TODO or resumable):
                raise CorrectionError("correction.error.card")
            if current_card(session, worker) is not None:
                raise CorrectionError("correction.error.card_in_progress")
            target = CardStatus.IN_PROGRESS
        else:
            start = _last_start(session, card)
            if (
                card.status is not CardStatus.IN_PROGRESS
                or started_by(session, card) != worker.id
                or start is None
                or start >= at
            ):
                raise CorrectionError("correction.error.card")
            target = CardStatus.DONE

    if card is not None and target is not None:
        transition_card(session, card, target, actor=actor)
        if kind is PunchKind.CARD_START:
            on_card_started(session, card, actor=actor)
    p = Punch(worker_id=worker.id, kind=kind, at=at, card_id=card.id if card else None)
    session.add(p)
    session.flush()
    _trace(session, p, CorrectionAction.ADD, reason, actor)
    return p


def set_presence(
    session: Session, code: str, present: bool, *, now: datetime, reason: str, actor: str
) -> Punch:
    """Présence corrigée en un clic, à l'heure actuelle : arrivée, retour de sortie ou départ.

    Mêmes contrôles et mêmes effets que si l'ouvrière avait pointé ; la correction est tracée.
    Une heure passée se corrige avec `add_punch`."""
    reason = _reason(session, reason)
    try:
        worker = find_worker(session, code)
        if not present:
            kind = PunchKind.DEPARTURE
        elif exit_in_progress(session, worker, now) is not None:
            kind = PunchKind.RETURN
        else:
            kind = PunchKind.ARRIVAL
        p = punch(session, code, kind, at=now, actor=actor)
    except UnknownWorkerError as exc:
        raise CorrectionError("correction.error.worker") from exc
    except PunchRefusedError as exc:
        raise CorrectionError(exc.key) from exc
    _trace(session, p, CorrectionAction.ADD, reason, actor)
    return p


def _is_cancelled(session: Session, punch_id: int) -> bool:
    return (
        session.query(PunchCorrection)
        .filter_by(punch_id=punch_id, action=CorrectionAction.CANCEL)
        .first()
        is not None
    )


def cancel_punch(session: Session, punch_id: int, *, reason: str, actor: str) -> None:
    """Annule un pointage erroné. Un pointage qui a changé l'état d'une carte ne s'annule que
    s'il s'agit d'un départ ou d'une sortie (la carte reprend) ou d'un retour (elle se remet en
    pause, ADR 0039) ou d'un arrêt par panne (ADR 0056), dernier pointage de la carte."""
    reason = _reason(session, reason)
    p = session.get(Punch, punch_id)
    if p is None:
        raise CorrectionError("correction.error.unknown")
    if _is_cancelled(session, punch_id):
        raise CorrectionError("correction.error.already_cancelled")
    if p.card_id is not None:
        card = session.get(Card, p.card_id)
        last_on_card = (
            valid_punches(session)
            .filter(Punch.card_id == p.card_id)
            .order_by(Punch.at.desc(), Punch.id.desc())
            .first()
        )
        if (
            card is None
            or p.kind not in _REVERSIBLE
            or card.status is not _REVERSIBLE[p.kind][0]
            or last_on_card is None
            or last_on_card.id != p.id
        ):
            raise CorrectionError("correction.error.card")
        transition_card(session, card, _REVERSIBLE[p.kind][1], actor=actor)
    _trace(session, p, CorrectionAction.CANCEL, reason, actor)


@dataclass(frozen=True)
class HistoryRow:
    punch: Punch
    added_reason: str | None
    cancelled_reason: str | None


def punch_history(session: Session, worker: Worker, limit: int = 200) -> list[HistoryRow]:
    """Pointages d'une ouvrière, du plus récent au plus ancien, annulés compris."""
    punches = (
        session.query(Punch)
        .filter_by(worker_id=worker.id)
        .order_by(Punch.at.desc(), Punch.id.desc())
        .limit(limit)
        .all()
    )
    corrections: dict[tuple[int, CorrectionAction], str] = {
        (c.punch_id, c.action): c.reason
        for c in session.query(PunchCorrection).filter(
            PunchCorrection.punch_id.in_([p.id for p in punches])
        )
    }
    return [
        HistoryRow(
            punch=p,
            added_reason=corrections.get((p.id, CorrectionAction.ADD)),
            cancelled_reason=corrections.get((p.id, CorrectionAction.CANCEL)),
        )
        for p in punches
    ]
