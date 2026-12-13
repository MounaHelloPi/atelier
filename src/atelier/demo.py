"""Semaine de démo (tâche 4.4, ADR 0030) : `python -m atelier.demo`.

Données fictives, toujours identiques : même graine et même date, mêmes données. L'atelier est
*joué* avec ses vraies fonctions (pointage, coupe, plan vérifié, contrôle, envoi), pas rempli
table par table : ce que la démo montre est un état que l'application sait produire.

Le plan de chaque journée vient d'une règle simple écrite ici, enregistrée comme un plan fait à
la main : aucune décision n'est attribuée à l'agent. Ni le modèle ni la boutique ne sont
appelés (`FakeShop`). Une base qui contient déjà quelque chose est refusée.
"""

import argparse
import random
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from faker import Faker
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from atelier.blockages import close_blockage, open_blockage, open_blockages
from atelier.board import next_card
from atelier.clock import from_local, set_workshop_timezone, simulate, to_local
from atelier.config import DEMO_SKUS, load_settings
from atelier.cutting import record_cut
from atelier.db import make_engine, make_session_factory
from atelier.i18n import translate
from atelier.models import (
    Article,
    Base,
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    Event,
    Operation,
    ProductionOrder,
    PunchKind,
    Variant,
    Worker,
)
from atelier.orders import (
    StepInput,
    create_article,
    create_operation,
    create_order,
    launch_order,
    save_tech_sheet,
)
from atelier.planning.schemas import CardView, PlannedCard, PlanProposal, Snapshot, UnassignedCard
from atelier.planning.service import build_snapshot, manual_plan, set_skills, validate_plan
from atelier.planning.verifier import competent
from atelier.punching import create_worker, current_card, punch
from atelier.quality import DefectCount, record_defects
from atelier.rework import awaits_result, create_rework, record_result, rework_cards
from atelier.shipments import (
    ready_to_ship,
    send_shipment,
    update_order_after_shipment,
    validate_shipment,
)
from atelier.shop import FakeShop

SEED = 20270115
OWNER = "owner"
TICK = timedelta(minutes=5)
OPENING, PLANNING, REVIEW, CLOSING = time(8), time(8, 15), time(15), time(16)
HISTORY_DAYS = 5  # jours ouvrés avant le jour de la démo
LAST_DAY = HISTORY_DAYS - 1  # la veille de la démo
BATCH_SIZE = 10
MIN_BATCHES = 5
CUT_MINUTES_PER_PIECE = 2

HOODIE, TROUSERS, JACKET = DEMO_SKUS
# Opération : nom, secondes par pièce.
OPERATIONS = {
    "ASSEMB": ("Assemblage", 900),
    "SURJET": ("Surjet", 480),
    "BRODE": ("Broderie", 600),
    "FINIT": ("Finition", 480),
}
ARTICLES = {
    HOODIE: ("Hoodie molleton", ("ASSEMB", "SURJET", "FINIT")),
    TROUSERS: ("Pantalon droit", ("ASSEMB", "SURJET", "FINIT")),
    JACKET: ("Veste brodée", ("ASSEMB", "BRODE", "FINIT")),
}
# Code : opérations connues, sait couper. C06 est seule à broder et absente le jour de la démo.
WORKERS = {
    "C01": (("ASSEMB", "SURJET"), True),
    "C02": (("ASSEMB", "FINIT"), False),
    "C03": (("ASSEMB", "SURJET"), False),
    "C04": (("FINIT", "SURJET"), True),
    "C05": (("ASSEMB", "FINIT"), False),
    "C06": (("BRODE",), False),
}
ABSENT_ON_DEMO_DAY = "C06"


@dataclass(frozen=True)
class DemoOrder:
    day: int  # jour de création ; 0 est le premier jour de la semaine
    sku: str
    quantity: int
    due_in: int  # jours avant l'échéance
    urgent: bool = False


ORDERS = (
    DemoOrder(0, HOODIE, 60, 6),
    DemoOrder(0, TROUSERS, 50, 7),
    DemoOrder(1, JACKET, 40, 9),
    DemoOrder(2, HOODIE, 50, 7, urgent=True),
    DemoOrder(3, TROUSERS, 60, 15),
    DemoOrder(3, JACKET, 50, 12),
)
CUT_WAITING = DemoOrder(LAST_DAY, HOODIE, 40, 18)  # lancé la veille au soir
DRAFT = DemoOrder(LAST_DAY, TROUSERS, 30, 21)


class DatabaseNotEmptyError(RuntimeError):
    """La base contient déjà des données : rien n'est écrit."""


def is_empty(session: Session) -> bool:
    return all(
        session.execute(select(table).limit(1)).first() is None
        for table in Base.metadata.sorted_tables
    )


def _days(last: date) -> list[date]:
    """Les jours ouvrés de la semaine, puis le jour de la démo."""
    days: list[date] = []
    day = last
    while len(days) < HISTORY_DAYS:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            days.insert(0, day)
    return [*days, last]


def propose(snapshot: Snapshot) -> PlanProposal:
    """Plan simple, que le code vérifie comme les autres : cartes en cours, puis en pause, puis
    coupes (elles alimentent l'atelier), urgence et échéance ; chacune va à l'ouvrière présente
    et compétente la moins chargée."""
    present = [w for w in snapshot.workers if w.present]
    runner = {w.current_card_id: w.code for w in present if w.current_card_id is not None}
    load = {w.code: 0 for w in present}
    queue = {w.code: 0 for w in present}

    def rank(card: CardView) -> tuple[object, ...]:
        state = 0 if card.id in runner else 1 if card.status == "paused" else 2
        lot = (card.order_id, card.batch_number or 0, card.step or 0, card.id)
        return (state, card.kind != "cutting", not card.urgent, card.due_date, *lot)

    assigned: list[PlannedCard] = []
    unassigned: list[UnassignedCard] = []
    waiting: set[tuple[object, ...]] = set()  # lots dont une étape reste sans ouvrière
    for card in sorted(snapshot.cards, key=rank):
        lot = (card.order_id, card.variant, card.batch_number)
        able = [w.code for w in present if competent(w, card)]
        worker: str | None = None
        if card.id in runner:
            worker = runner[card.id]
        elif card.blocked or (card.kind == "batch" and lot in waiting):
            worker = None
        elif card.status == "paused" and card.held_by in load:
            worker = card.held_by
        elif able:
            worker = min(able, key=lambda code: (load[code], code))
        if worker is None:
            # La vraie raison (recette, point 5) : bloquée, étape d'avant, ou personne.
            if card.blocked and card.id not in runner:
                cause = translate("fr", f"blockage.cause.{card.blocked}")
                reason = translate("fr", "demo.unassigned_blocked", cause=cause)
            elif card.kind == "batch" and lot in waiting and not able:
                reason = translate("fr", "demo.unassigned_nobody")
            elif card.kind == "batch" and lot in waiting:
                reason = translate("fr", "demo.unassigned_waiting")
            else:
                reason = translate("fr", "demo.unassigned_nobody")
            if card.kind == "batch":
                waiting.add(lot)
            unassigned.append(UnassignedCard(card_id=card.id, reason=reason))
            continue
        assigned.append(PlannedCard(card_id=card.id, worker_code=worker, position=queue[worker]))
        queue[worker] += 1
        load[worker] += card.estimated_minutes or CUT_MINUTES_PER_PIECE * card.quantity
    return PlanProposal(assignments=assigned, unassigned=unassigned)


@dataclass
class _Week:
    """La semaine jouée pas à pas ; `at` est l'heure simulée, en UTC."""

    session: Session
    at: datetime
    rng: random.Random = field(default_factory=lambda: random.Random(SEED))
    shop: FakeShop = field(default_factory=lambda: FakeShop(dict.fromkeys(DEMO_SKUS, "active")))
    here: set[str] = field(default_factory=set)
    busy: dict[str, datetime] = field(default_factory=dict)  # code -> fin prévue de sa carte
    remaining: dict[int, timedelta] = field(default_factory=dict)  # carte en pause -> reste
    replan: bool = False

    def setup(self) -> None:
        s = self.session
        ops = {
            code: create_operation(s, code, name, actor=OWNER).id
            for code, (name, _) in OPERATIONS.items()
        }
        for sku, (name, codes) in ARTICLES.items():
            article = create_article(s, name, actor=OWNER)
            s.add(Variant(article_id=article.id, sku=sku))
            steps = [
                StepInput(operation_id=ops[c], estimated_seconds_per_piece=OPERATIONS[c][1])
                for c in codes
            ]
            save_tech_sheet(s, article, instructions="", steps=steps, actor=OWNER)
        faker = Faker("fr_FR")
        faker.seed_instance(SEED)
        for code, (known, can_cut) in WORKERS.items():
            worker = create_worker(s, code, faker.unique.first_name_female(), actor=OWNER)
            set_skills(s, worker, {ops[c] for c in known}, can_cut=can_cut, actor=OWNER)

    # Propriétaire --------------------------------------------------------------------
    def create(self, spec: DemoOrder) -> ProductionOrder:
        article = self.session.scalars(
            select(Article).join(Variant).where(Variant.sku == spec.sku)
        ).one()
        return create_order(
            self.session,
            self.shop,
            article,
            {spec.sku: spec.quantity},
            to_local(self.at).date() + timedelta(days=spec.due_in),
            urgent=spec.urgent,
            actor=OWNER,
        )

    def launch(self, spec: DemoOrder) -> None:
        launch_order(self.session, self.create(spec), actor=OWNER)
        self.replan = True

    def plan(self) -> None:
        snapshot = build_snapshot(self.session, self.at, min_batches=MIN_BATCHES)
        plan = manual_plan(
            self.session, propose(snapshot), at=self.at, min_batches=MIN_BATCHES, actor=OWNER
        )
        validate_plan(self.session, plan, at=self.at, min_batches=MIN_BATCHES, actor=OWNER)
        self.replan = False

    def review(self, day: int) -> None:
        """Fin de journée : résultats des retouches, pièces abîmées, envois."""
        s = self.session
        for order in s.scalars(select(ProductionOrder).order_by(ProductionOrder.id)).all():
            for card in rework_cards(s, order):
                if awaits_result(card):
                    record_result(s, card, sellable=card.quantity - 1, actor=OWNER)
            for variant_id, quantity in ready_to_ship(s, order).items():
                self.inspect(order, variant_id, quantity, day)
            if ready_to_ship(s, order):
                batch_id = str(uuid.UUID(int=self.rng.getrandbits(128), version=4))
                shipment = validate_shipment(s, order, actor=OWNER, batch_id=batch_id)
                send_shipment(s, self.shop, shipment, actor=OWNER)
                update_order_after_shipment(s, order, actor=OWNER)

    def inspect(self, order: ProductionOrder, variant_id: int, quantity: int, day: int) -> None:
        """Premier ordre : une retouche faite pendant la semaine. La veille de la démo : deux
        pièces encore à retoucher, sans carte."""
        first = order.id == 1 and not rework_cards(self.session, order)
        if not first and day != LAST_DAY:
            return
        count = DefectCount(ready=quantity, rework=3 if first else 2, scrap=1 if first else 0)
        record_defects(self.session, order, {variant_id: count}, actor=OWNER)
        if first:
            create_rework(
                self.session,
                order,
                variant_id,
                quantity=count.rework,
                waiting=count.rework,
                operation_id=order.steps[-1].operation_id,
                estimated_minutes=30,
                actor=OWNER,
            )
            self.replan = True

    def machine_down(self) -> None:
        op = self.session.scalars(select(Operation).where(Operation.code == "SURJET")).one()
        open_blockage(
            self.session, BlockageCause.MACHINE, at=self.at, actor=OWNER, operation_id=op.id
        )
        self.replan = True

    def machine_repaired(self) -> None:
        for blockage in open_blockages(self.session):
            close_blockage(self.session, blockage, at=self.at, actor=OWNER)
        self.replan = True

    def evening_before(self) -> None:
        """Un ordre dont la coupe attend la matière, et un brouillon à lancer pendant la démo."""
        self.launch(CUT_WAITING)
        cut = self.session.scalars(select(Card).order_by(Card.id.desc())).first()
        assert cut is not None
        open_blockage(self.session, BlockageCause.MATERIAL, at=self.at, actor=OWNER, card_id=cut.id)
        self.create(DRAFT)

    # Ouvrières -----------------------------------------------------------------------
    def _workers(self) -> list[Worker]:
        return list(self.session.scalars(select(Worker).order_by(Worker.code)))

    def _punch(self, worker: Worker, kind: PunchKind, card: Card | None = None) -> None:
        punch(self.session, worker.code, kind, at=self.at, card_id=card.id if card else None)

    def arrive(self, absent: str | None) -> None:
        for worker in self._workers():
            if worker.code != absent:
                self._punch(worker, PunchKind.ARRIVAL)
                self.here.add(worker.code)

    def leave(self) -> None:
        """Départ : la carte en cours passe en pause, son reste est gardé pour le lendemain."""
        for worker in self._workers():
            if worker.code not in self.here:
                continue
            card = current_card(self.session, worker)
            if card is not None:
                self.remaining[card.id] = self.busy.pop(worker.code) - self.at
            self._punch(worker, PunchKind.DEPARTURE)
        self.here.clear()

    def finish_cards(self) -> None:
        for worker in self._workers():
            if worker.code not in self.busy or self.busy[worker.code] > self.at:
                continue
            card = current_card(self.session, worker)
            assert card is not None
            self._punch(worker, PunchKind.CARD_END, card)
            del self.busy[worker.code]
            if card.kind is CardKind.CUTTING:
                record_cut(
                    self.session, card, card.quantity, default_batch_size=BATCH_SIZE, actor=OWNER
                )
                self.replan = True

    def start_cards(self) -> None:
        for worker in self._workers():
            if worker.code not in self.here or worker.code in self.busy:
                continue
            card = next_card(self.session, worker, self.at)
            if card is None or not self._can_start(card):
                continue
            self._punch(worker, PunchKind.CARD_START, card)
            left = self.remaining.pop(card.id, None)
            self.busy[worker.code] = self.at + (left or self._duration(card))

    def _can_start(self, card: Card) -> bool:
        """L'étape précédente du même lot est finie."""
        steps = [s.operation_id for s in card.order.steps]
        if card.kind is not CardKind.BATCH or card.operation_id == steps[0]:
            return True
        before = self.session.scalars(
            select(Card).where(
                Card.order_id == card.order_id,
                Card.variant_id == card.variant_id,
                Card.batch_number == card.batch_number,
                Card.operation_id == steps[steps.index(card.operation_id or 0) - 1],
            )
        ).one()
        return before.status is CardStatus.DONE

    def _duration(self, card: Card) -> timedelta:
        """Temps de la fiche, avec un écart tiré par carte, jamais lié à l'ouvrière."""
        if card.estimated_minutes is not None:
            minutes = float(card.estimated_minutes)
        elif card.operation is not None:
            minutes = OPERATIONS[card.operation.code][1] * card.quantity / 60
        else:
            minutes = float(CUT_MINUTES_PER_PIECE * card.quantity)
        return timedelta(minutes=round(minutes * self.rng.uniform(0.85, 1.2)))

    # Journée -------------------------------------------------------------------------
    def script(self, day: int) -> dict[time, Callable[[], None]]:
        """Ce qui arrive à heure fixe."""

        def open_day() -> None:
            self.arrive(ABSENT_ON_DEMO_DAY if day == HISTORY_DAYS else None)
            for spec in ORDERS:
                if spec.day == day:
                    self.launch(spec)

        actions: dict[time, Callable[[], None]] = {
            OPENING: open_day,
            PLANNING: self.plan,
            REVIEW: lambda: self.review(day),
            CLOSING: self.leave,
        }
        if day == 2:
            actions |= {time(10): self.machine_down, time(12): self.machine_repaired}
        if day == LAST_DAY:
            actions[time(15, 30)] = self.evening_before
        return actions

    def play(self, day: int, day_date: date, now: datetime) -> None:
        actions = self.script(day)
        self.at = from_local(datetime.combine(day_date, OPENING))
        end = min(from_local(datetime.combine(day_date, CLOSING)), now)
        while self.at <= end:
            hour = to_local(self.at).time()
            self.finish_cards()
            if hour in actions:
                actions[hour]()
            if self.here and self.replan and hour > PLANNING:
                self.plan()
            self.start_cards()
            self.at += TICK


def fill(session: Session, now: datetime) -> None:
    """Joue la semaine qui précède `now` (UTC), puis le début de la journée ; l'appelant valide
    la transaction. Pendant ce temps, l'heure de l'application est celle de la semaine jouée."""
    if not is_empty(session):
        raise DatabaseNotEmptyError
    days = _days(to_local(now).date())
    week = _Week(session, from_local(datetime.combine(days[0], time(7, 30))))
    simulate(lambda: week.at)
    try:
        week.setup()
        for index, day in enumerate(days):
            week.play(index, day, now)
        session.flush()
    finally:
        simulate(None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m atelier.demo")
    # Au redémarrage du conteneur : une base déjà remplie n'est pas une erreur.
    parser.add_argument("--si-vide", action="store_true", dest="if_empty")
    args = parser.parse_args(argv)
    settings = load_settings()

    def say(key: str) -> None:
        print(translate(settings.locale, key))

    if settings.demo_now is None:
        say("demo.error.no_date")
        return 1
    set_workshop_timezone(settings.timezone)
    engine = make_engine(settings.database_url)
    try:
        if not inspect(engine).has_table(Event.__tablename__):
            say("demo.error.no_schema")
            return 1
        with make_session_factory(engine)() as session:
            try:
                fill(session, from_local(settings.demo_now))
            except DatabaseNotEmptyError:
                say("demo.kept" if args.if_empty else "demo.error.not_empty")
                return 0 if args.if_empty else 1
            session.commit()
    finally:
        engine.dispose()
    say("demo.ready")
    return 0


if __name__ == "__main__":
    sys.exit(main())
