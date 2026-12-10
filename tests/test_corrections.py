"""Tâche 2.4 : correction des pointages par la propriétaire, motif obligatoire, ajout seul."""

from datetime import date, datetime, timedelta

import pytest
from atelier.corrections import CorrectionError, add_punch, cancel_punch, punch_history
from sqlalchemy.orm import Session

from atelier.models import (
    Article,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    OrderLine,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    Punch,
    PunchKind,
    Variant,
    Worker,
)
from atelier.planning.agent import TOOLS
from atelier.planning.incidents import INCIDENT_TOOLS
from atelier.punching import (
    PunchRefusedError,
    card_duration_seconds,
    create_worker,
    is_present,
    operation_time,
    punch,
)

T0 = datetime(2027, 1, 4, 8, 0)
NOW = T0 + timedelta(days=1, hours=2)
WHY = "Oubli de pointage signalé le lendemain"


@pytest.fixture
def setup(session: Session) -> dict[str, Card]:
    op = Operation(code="ASM", name="Assemblage")
    article = Article(name="Hoodie")
    order = ProductionOrder(article=article, due_date=date(2027, 1, 10))
    order.lines.append(OrderLine(variant=Variant(article=article, sku="H-S"), quantity=20))
    order.steps.append(OrderStep(position=0, operation=op, estimated_seconds_per_piece=60))
    order.status = OrderStatus.IN_PRODUCTION
    session.add(order)
    session.flush()
    cards = {}
    for n in (1, 2):
        c = Card(order=order, kind=CardKind.BATCH, operation=op, quantity=10, batch_number=n)
        session.add(c)
        cards[f"b{n}"] = c
    session.flush()
    create_worker(session, "A12", "Amel", actor="owner")
    return cards


def _forgot_departure(session: Session, card: Card) -> None:
    """A12 commence le lot à 15 h et part sans pointer son départ."""
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0 + timedelta(hours=7), card_id=card.id)


def test_reason_is_mandatory(session: Session, setup: dict[str, Card]) -> None:
    with pytest.raises(CorrectionError) as err:
        add_punch(session, "A12", PunchKind.ARRIVAL, at=T0, now=NOW, reason="  ", actor="owner")
    assert err.value.key == "correction.error.reason"
    assert session.query(Punch).count() == 0


def test_first_name_in_the_reason_is_refused(session: Session, setup: dict[str, Card]) -> None:
    with pytest.raises(CorrectionError) as err:
        add_punch(
            session, "A12", PunchKind.ARRIVAL, at=T0, now=NOW, reason="Amel a oublié", actor="o"
        )
    assert err.value.key == "correction.error.name"


def test_forgotten_departure_pauses_the_card_and_fixes_its_duration(
    session: Session, setup: dict[str, Card]
) -> None:
    card = setup["b1"]
    _forgot_departure(session, card)
    # Le lendemain, elle arrive : la carte de la veille la bloque.
    punch(session, "A12", PunchKind.ARRIVAL, at=T0 + timedelta(days=1))
    with pytest.raises(PunchRefusedError):
        punch(session, "A12", PunchKind.CARD_START, at=NOW, card_id=setup["b2"].id)

    added = add_punch(
        session,
        "A12",
        PunchKind.DEPARTURE,
        at=T0 + timedelta(hours=9),
        now=NOW,
        reason=WHY,
        actor="owner",
    )
    assert added.card_id == card.id and card.status is CardStatus.PAUSED
    assert card_duration_seconds(session, card) == 2 * 3600  # et non toute la nuit
    # Elle peut reprendre son lot ou en commencer un autre.
    punch(session, "A12", PunchKind.CARD_START, at=NOW, card_id=setup["b2"].id)


def test_forgotten_card_end_finishes_the_card(session: Session, setup: dict[str, Card]) -> None:
    card = setup["b1"]
    _forgot_departure(session, card)
    add_punch(
        session,
        "A12",
        PunchKind.CARD_END,
        at=T0 + timedelta(hours=8),
        now=NOW,
        card_id=card.id,
        reason=WHY,
        actor="owner",
    )
    assert card.status is CardStatus.DONE
    assert card_duration_seconds(session, card) == 3600


def test_forgotten_card_start_and_end(session: Session, setup: dict[str, Card]) -> None:
    card = setup["b1"]
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    for kind, hours in ((PunchKind.CARD_START, 1), (PunchKind.CARD_END, 2)):
        add_punch(
            session,
            "A12",
            kind,
            at=T0 + timedelta(hours=hours),
            now=NOW,
            card_id=card.id,
            reason=WHY,
            actor="owner",
        )
    assert card.status is CardStatus.DONE
    assert card_duration_seconds(session, card) == 3600
    # La médiane suit : 1 lot de 10 pièces en 1 h = 360 s par pièce.
    t = operation_time(
        session, card.operation_id or 0, estimated_seconds_per_piece=60, min_batches=1
    )
    assert t.measured_seconds_per_piece == 360


def test_added_punch_refusals(session: Session, setup: dict[str, Card]) -> None:
    card = setup["b1"]

    def refused(kind: PunchKind, at: datetime, card_id: int | None = None) -> str:
        with pytest.raises(CorrectionError) as err:
            add_punch(
                session, "A12", kind, at=at, now=NOW, card_id=card_id, reason=WHY, actor="owner"
            )
        return err.value.key

    assert refused(PunchKind.ARRIVAL, NOW + timedelta(minutes=1)) == "correction.error.future"
    assert refused(PunchKind.EXIT, T0) == "correction.error.kind"
    assert refused(PunchKind.CARD_END, T0, card.id) == "correction.error.card"
    assert refused(PunchKind.CARD_START, T0) == "correction.error.card"
    with pytest.raises(CorrectionError):
        add_punch(session, "ZZ9", PunchKind.ARRIVAL, at=T0, now=NOW, reason=WHY, actor="owner")


def test_cancelled_punch_stays_readable_and_stops_counting(
    session: Session, setup: dict[str, Card]
) -> None:
    wrong = punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    assert is_present(session, _worker(session), T0)
    cancel_punch(session, wrong.id, reason="Code tapé par erreur", actor="owner")
    assert not is_present(session, _worker(session), T0)
    # Le pointage d'origine reste en base, intact, et l'historique le montre annulé.
    assert session.get(Punch, wrong.id) is not None
    rows = punch_history(session, _worker(session))
    assert [(r.punch.id, r.cancelled_reason) for r in rows] == [(wrong.id, "Code tapé par erreur")]
    # On peut alors pointer l'arrivée.
    punch(session, "A12", PunchKind.ARRIVAL, at=T0 + timedelta(minutes=1))


def _worker(session: Session) -> Worker:
    return session.query(Worker).filter_by(code="A12").one()


def test_cancelling_a_departure_resumes_its_card(session: Session, setup: dict[str, Card]) -> None:
    card = setup["b1"]
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    departure = punch(session, "A12", PunchKind.DEPARTURE, at=T0 + timedelta(hours=1))
    assert card.status is CardStatus.PAUSED
    cancel_punch(session, departure.id, reason="Départ pointé par erreur", actor="owner")
    assert card.status is CardStatus.IN_PROGRESS
    punch(session, "A12", PunchKind.CARD_END, at=T0 + timedelta(hours=3), card_id=card.id)
    assert card_duration_seconds(session, card) == 3 * 3600


def test_cancel_refusals(session: Session, setup: dict[str, Card]) -> None:
    card = setup["b1"]
    punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    start = punch(session, "A12", PunchKind.CARD_START, at=T0, card_id=card.id)
    with pytest.raises(CorrectionError) as err:
        cancel_punch(session, start.id, reason=WHY, actor="owner")
    assert err.value.key == "correction.error.card"
    arrival = session.query(Punch).filter_by(kind=PunchKind.ARRIVAL).one()
    cancel_punch(session, arrival.id, reason=WHY, actor="owner")
    with pytest.raises(CorrectionError) as err:
        cancel_punch(session, arrival.id, reason=WHY, actor="owner")
    assert err.value.key == "correction.error.already_cancelled"
    with pytest.raises(CorrectionError):
        cancel_punch(session, 999, reason=WHY, actor="owner")


def test_every_correction_is_traced_with_its_reason(
    session: Session, setup: dict[str, Card]
) -> None:
    p = punch(session, "A12", PunchKind.ARRIVAL, at=T0)
    cancel_punch(session, p.id, reason="Erreur de code", actor="owner")
    add_punch(session, "A12", PunchKind.ARRIVAL, at=T0, now=NOW, reason=WHY, actor="owner")
    events = session.query(Event).filter_by(kind="punch.corrected").order_by(Event.id).all()
    assert [(e.payload["action"], e.payload["reason"], e.actor) for e in events] == [
        ("cancel", "Erreur de code", "owner"),
        ("add", WHY, "owner"),
    ]
    assert all("Amel" not in str(e.payload) for e in session.query(Event))


def test_the_agent_has_no_tool_to_correct() -> None:
    names = {t["name"] for t in TOOLS + INCIDENT_TOOLS}
    assert names == {"list_workers", "list_cards", "submit_plan", "submit_incident"}
