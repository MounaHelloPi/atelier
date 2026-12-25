"""Lot de changements proposé par l'agent (ADR 0039) : simulé, montré, puis appliqué en bloc.

`apply_changes` fait tout le travail avec les fonctions des formulaires : les faits, puis le plan
construit par le code. L'outil de l'agent l'appelle et annule la transaction ; la validation de la
propriétaire l'appelle et la garde, si le résultat est encore celui qu'elle a vu.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, close_blockage, open_blockage, open_blockages
from atelier.board import without_task
from atelier.breakdowns import break_down
from atelier.chat.drafts import CardRefusedError, OrderDraft, order_errors, order_request
from atelier.clock import workshop_day
from atelier.corrections import CorrectionError, cancel_punch, set_presence
from atelier.events import record_event
from atelier.i18n import translate
from atelier.machines import (
    MachineError,
    machine_of,
    place_worker,
    set_down,
    set_running,
)
from atelier.models import (
    Article,
    Blockage,
    BlockageCause,
    Card,
    CardStatus,
    ChatCard,
    Event,
    Machine,
    Operation,
    Plan,
    PlanStatus,
    ProductionOrder,
    Punch,
    PunchKind,
    Variant,
    Worker,
)
from atelier.names import worker_names
from atelier.orders import cancel_order, create_order, launch_order, set_urgent
from atelier.picks import chosen_lots, put_urgent_first, restore_choice
from atelier.planning.service import (
    Decision,
    PlanRefusedError,
    copy_followed_plan,
    current_plan,
    pending_plan,
    plan_by_code,
    restore_plan,
    validate_plan,
)
from atelier.punching import (
    PunchRefusedError,
    UnknownWorkerError,
    find_worker,
    started_by,
    valid_punches,
)
from atelier.shop import ShopGateway, ShopUnavailableError, SkuCheck
from atelier.states import transition_card
from atelier.variants import article_prefixes, possible_skus, sku_part

APPLIED = "changes.applied"


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# Ce que l'agent peut demander ------------------------------------------------------------
class PresenceChange(_Strict):
    """Arrivée ou départ, toujours à l'heure de la validation : aucun champ pour une heure."""

    type: Literal["presence"]
    worker_code: str = Field(min_length=1, max_length=32)
    present: bool


class UrgencyChange(_Strict):
    type: Literal["urgency"]
    order_id: int
    urgent: bool


class OrderChange(OrderDraft):
    """Nouvel ordre, créé et lancé."""

    type: Literal["order"]


class _Target(_Strict):
    # L'agent peut omettre le champ vide : le schéma de l'outil n'est pas imposé par l'API.
    operation: str | None = Field(default=None, max_length=32)
    card_id: int | None = None

    @model_validator(mode="after")
    def _one_target(self) -> "_Target":
        if (self.operation is None) == (self.card_id is None):
            raise ValueError("exactly one target")
        return self


class BlockageChange(_Target):
    type: Literal["blockage"]
    cause: BlockageCause


class ReleaseChange(_Target):
    type: Literal["release"]


class MachineChange(_Strict):
    """Machine en panne ou qui remarche. `replan` : elle demande aussi de refaire le plan ; sinon
    rien n'est redonné tout seul (ADR 0056)."""

    type: Literal["machine"]
    machine_id: int
    down: bool
    replan: bool = False


class PlacementChange(_Strict):
    """Habitude d'une machine (ADR 0060) ; `worker_code` None : plus personne."""

    type: Literal["placement"]
    machine_id: int
    worker_code: str | None = Field(max_length=32)


Change = Annotated[
    PresenceChange
    | UrgencyChange
    | OrderChange
    | BlockageChange
    | ReleaseChange
    | MachineChange
    | PlacementChange,
    Field(discriminator="type"),
]


class ChangesRequest(_Strict):
    changes: list[Change] = Field(min_length=1, max_length=20)


# Ce que la propriétaire voit ----------------------------------------------------------------
class LotLine(_Strict):
    """Une carte du plan proposé. Une carte d'un ordre du lot n'existe pas encore : ni numéro de
    carte ni numéro d'ordre, seulement son rang parmi les nouveaux ordres."""

    card_id: int | None
    order_id: int | None
    new_order: int | None
    sku: str
    operation: str | None  # nom ; None : coupe
    worker_code: str | None = None
    changed: bool = False  # autre ouvrière que dans le plan suivi
    reason: str | None = None  # sans ouvrière : pourquoi


class LotResult(_Strict):
    facts: list[str]
    effects: list[str]
    alerts: list[str]
    assigned: list[LotLine]
    unassigned: list[LotLine]

    def same_as(self, other: "LotResult") -> bool:
        """Les alertes dépendent de l'heure qui passe : elles ne périment pas la proposition."""
        return self.model_copy(update={"alerts": []}) == other.model_copy(update={"alerts": []})


class ChangesDraft(_Strict):
    changes: list[Change] = Field(min_length=1, max_length=20)
    result: LotResult


class StaleChangesError(RuntimeError):
    """L'atelier a changé : le lot ne donnerait plus ce que la propriétaire a vu."""


@dataclass
class AppliedLot:
    result: LotResult
    plan: Plan
    previous_plan_id: int | None
    undo: list[dict[str, Any]]


# Références -----------------------------------------------------------------------------------
def find_skus(
    session: Session, shop: ShopGateway, article_id: int, colors: list[str], sizes: list[str]
) -> dict[str, list[str]]:
    """Références couleur x taille d'un article, bâties par le code (« …-COULEUR-TAILLE ») :
    l'agent n'en invente aucune. `not_in_shop` : à commander quand même, mais la boutique ne les
    connaît pas encore (ADR 0064)."""
    article = session.get(Article, article_id)
    if article is None:
        raise CardRefusedError("form.error.article")
    prefixes = article_prefixes(session, article)
    found: list[str] = []
    missing: list[str] = []
    for color in dict.fromkeys(sku_part(c) for c in colors):
        for size in dict.fromkeys(sku_part(s) for s in sizes):
            skus = possible_skus(prefixes, color, size)
            existing = [sku for sku in skus if shop.check_sku(sku).exists]
            found += existing or skus[:1]
            if not existing:
                missing.append(f"{color} {size}")
    return {"skus": found, "not_in_shop": missing}


class _CheckedShop:
    """Vérifie toutes les références avant la première écriture : la base n'est jamais
    verrouillée pendant un appel à la boutique, les pointages restent libres. Boutique
    injoignable : dit seulement si une référence en dépend (ADR 0064)."""

    def __init__(self, shop: ShopGateway, changes: Sequence[Change]) -> None:
        skus = {line.sku.strip() for c in changes if isinstance(c, OrderChange) for line in c.lines}
        self._checks: dict[str, SkuCheck] = {}
        self._down: ShopUnavailableError | None = None
        try:
            for sku in sorted(skus):
                self._checks[sku] = shop.check_sku(sku)
        except ShopUnavailableError as err:
            self._down = err
        self.add_stock_entry = shop.add_stock_entry

    def check_sku(self, sku: str) -> SkuCheck:
        if sku not in self._checks and self._down is not None:
            raise self._down
        return self._checks[sku]


# Appliquer ---------------------------------------------------------------------------------------
@dataclass
class _Lot:
    """État pendant l'application : phrases montrées, et de quoi tout défaire."""

    session: Session
    shop: ShopGateway
    at: datetime
    actor: str
    locale: str
    min_batches: int
    names: dict[str, str]  # code -> prénom : la carte et l'assistant ne montrent pas de code
    facts: list[str] = field(default_factory=list)
    effects: list[str] = field(default_factory=list)
    undo: list[dict[str, Any]] = field(default_factory=list)
    new_orders: list[int] = field(default_factory=list)
    freed: list[str] = field(default_factory=list)  # ouvrières dont la machine est en panne

    def t(self, key: str, **params: object) -> str:
        return translate(self.locale, f"chat.changes.{key}", **params)

    def card_name(self, card: Card) -> str:
        work = card.operation.name if card.operation else translate(self.locale, "plan.cutting")
        return self.t("card", card=card.id, operation=work, order=card.order_id)

    def urgent_first(self, order_id: int) -> None:
        """Comme par formulaire : une commande urgente passe devant le choix du jour déjà fait."""
        day = workshop_day(self.at)
        before = chosen_lots(self.session, day)
        put_urgent_first(self.session, day, order_id, actor=self.actor)
        after = chosen_lots(self.session, day)
        if after != before:
            self.effects.append(self.t("effect.chosen"))
            self.undo.append(
                {"type": "choice", "day": day.isoformat(), "before": before, "after": after}
            )

    def presence(self, change: PresenceChange) -> None:
        p = set_presence(
            self.session,
            change.worker_code,
            change.present,
            now=self.at,
            reason=self.t("reason"),
            actor=self.actor,
        )
        name = self.names[find_worker(self.session, change.worker_code).code]
        self.facts.append(self.t("fact.present" if change.present else "fact.absent", worker=name))
        self.effects.append(self.t("effect.punch", worker=name))
        if p.card_id is not None:
            card = self.card_name(self.session.get_one(Card, p.card_id))
            key = "effect.paused" if p.kind is PunchKind.DEPARTURE else "effect.resumed"
            self.effects.append(self.t(key, card=card, worker=name))
        self.undo.append({"type": change.type, "punch_id": p.id})

    def urgency(self, change: UrgencyChange) -> None:
        order = self.session.get(ProductionOrder, change.order_id)
        if order is None:
            raise CardRefusedError("chat.card.error.order")
        if order.urgent is change.urgent:
            raise CardRefusedError("chat.changes.error.urgency_unchanged", order=order.id)
        try:
            set_urgent(self.session, order, change.urgent, actor=self.actor)
        except ValueError as err:
            raise CardRefusedError("day.error.urgent") from err
        key = "fact.urgent" if change.urgent else "fact.not_urgent"
        self.facts.append(self.t(key, order=order.id, article=order.article.name))
        self.undo.append({"type": change.type, "order_id": order.id, "urgent": change.urgent})
        if change.urgent:
            self.urgent_first(order.id)

    def order(self, change: OrderChange) -> None:
        session = self.session
        with order_errors():
            article, quantities = order_request(session, change, workshop_day(self.at))
            known = {v.sku for v in session.query(Variant).filter_by(article_id=article.id)}
            order = create_order(
                session,
                self.shop,
                article,
                quantities,
                change.due_date,
                urgent=change.urgent,
                actor=self.actor,
            )
        try:
            launch_order(session, order, actor=self.actor)
        except ValueError as err:
            raise CardRefusedError("chat.changes.error.no_sheet", article=article.name) from err
        sizes = set(quantities.values())
        total = sum(quantities.values())
        key = "fact.order_even" if len(quantities) > 1 and len(sizes) == 1 else "fact.order"
        self.facts.append(
            self.t(
                key,
                article=article.name,
                count=len(quantities),
                each=min(sizes),
                total=total,
                due=f"{change.due_date:%d/%m/%Y}",
                urgent=self.t("urgent") if change.urgent else self.t("ordinary"),
            )
        )
        self.facts.append(
            self.t("fact.lines", lines=", ".join(f"{s} × {q}" for s, q in quantities.items()))
        )
        self.effects.append(self.t("effect.launched", article=article.name, count=len(quantities)))
        if new := sorted(set(quantities) - known):
            self.effects.append(
                self.t("effect.variants", article=article.name, skus=", ".join(new))
            )
        self.new_orders.append(order.id)
        self.undo.append({"type": change.type, "order_id": order.id})
        if change.urgent:
            self.urgent_first(order.id)
        elif chosen_lots(session, workshop_day(self.at)):
            self.effects.append(self.t("effect.not_chosen"))

    def _target(self, change: _Target) -> tuple[dict[str, int | None], str]:
        """Cible en base et son nom à l'écran."""
        if change.card_id is not None:
            card = self.session.get(Card, change.card_id)
            if card is None:
                raise CardRefusedError("blockage.error.target")
            return {"operation_id": None, "card_id": card.id}, self.card_name(card)
        operation = self.session.query(Operation).filter_by(code=change.operation).one_or_none()
        if operation is None:
            raise CardRefusedError("chat.card.error.operation", codes=change.operation)
        return {"operation_id": operation.id, "card_id": None}, self.t(
            "operation", operation=operation.name
        )

    def blockage(self, change: BlockageChange) -> None:
        target, name = self._target(change)
        blockage = open_blockage(self.session, change.cause, at=self.at, actor=self.actor, **target)
        cause = translate(self.locale, f"blockage.cause.{change.cause.value}")
        self.facts.append(self.t("fact.blocked", target=name, cause=cause))
        self.undo.append({"type": change.type, "blockage_id": blockage.id})

    def release(self, change: ReleaseChange) -> None:
        target, name = self._target(change)
        blockage = next(
            (
                b
                for b in open_blockages(self.session)
                if (b.operation_id, b.card_id) == (target["operation_id"], target["card_id"])
            ),
            None,
        )
        if blockage is None:
            raise CardRefusedError("chat.changes.error.not_blocked", target=name)
        close_blockage(self.session, blockage, at=self.at, actor=self.actor)
        self.facts.append(self.t("fact.released", target=name))
        self.undo.append({"type": change.type, "blockage_id": blockage.id})

    def _machine(self, machine_id: int) -> Machine:
        machine = self.session.get(Machine, machine_id)
        if machine is None or not machine.active:
            raise CardRefusedError("chat.changes.error.machine")
        return machine

    def machine(self, change: MachineChange) -> None:
        machine = self._machine(change.machine_id)
        name = machine.name
        if (machine.down_since is not None) is change.down:
            raise CardRefusedError("chat.changes.error.machine_unchanged", machine=name)
        entry: dict[str, Any] = {"type": change.type, "machine_id": machine.id, "down": change.down}
        self.undo.append(entry)
        if not change.down:
            assert machine.down_since is not None
            entry["since"] = machine.down_since.isoformat()
            set_running(self.session, machine, actor=self.actor)
            self.facts.append(self.t("fact.machine_running", machine=name))
            return
        freed = break_down(
            self.session,
            machine,
            at=self.at,
            actor=self.actor,
            min_batches=self.min_batches,
            locale=self.locale,
        )
        self.facts.append(self.t("fact.machine_down", machine=name))
        if freed is None:
            return
        entry |= {
            "worker": freed.worker_code,
            "punch_id": freed.punch_id,
            "paused": list(freed.paused_ids),
        }
        self.freed.append(freed.worker_code)
        self.effects.append(
            self.t("effect.freed", worker=self.names[freed.worker_code], machine=name)
        )
        for card_id in (freed.card_id, *freed.paused_ids):
            if card_id is not None:
                card = self.card_name(self.session.get_one(Card, card_id))
                self.effects.append(self.t("effect.to_do_again", card=card))

    def placement(self, change: PlacementChange) -> None:
        machine = self._machine(change.machine_id)
        name = machine.name
        worker = None
        if change.worker_code is not None:
            try:
                worker = find_worker(self.session, change.worker_code)
            except UnknownWorkerError as err:
                raise CardRefusedError("chat.card.error.worker") from err
        if machine.worker is worker:
            raise CardRefusedError("chat.changes.error.machine_unchanged", machine=name)
        before = machine.worker.code if machine.worker else None
        left = machine_of(self.session, worker) if worker else None
        place_worker(self.session, machine, worker, actor=self.actor)
        if worker is not None:
            self.facts.append(self.t("fact.placed", worker=self.names[worker.code], machine=name))
        if before is not None:
            self.effects.append(
                self.t("effect.off_machine", worker=self.names[before], machine=name)
            )
        if left is not None:
            self.effects.append(self.t("effect.left", machine=left.name))
        if worker is None:
            self.facts.append(self.t("fact.nobody", machine=name))
        self.undo.append(
            {
                "type": change.type,
                "machine_id": machine.id,
                "worker": worker.code if worker else None,
                "before": before,
                "left": left.id if left else None,
            }
        )


def _no_repeat(changes: Sequence[Change]) -> None:
    """Deux changements sur la même chose se contredisent ou se répètent : rien n'est deviné."""
    seen: set[tuple[object, ...]] = set()
    for change in changes:
        if isinstance(change, PresenceChange):
            key: tuple[object, ...] = ("worker", change.worker_code.strip().upper())
        elif isinstance(change, UrgencyChange):
            key = ("order", change.order_id)
        elif isinstance(change, OrderChange):
            continue
        elif isinstance(change, MachineChange):
            key = ("machine", change.machine_id)
        elif isinstance(change, PlacementChange):
            key = ("placement", change.machine_id)
            if change.worker_code is not None:
                placed = ("placed", change.worker_code.strip().upper())
                if placed in seen:
                    raise CardRefusedError("chat.changes.error.twice")
                seen.add(placed)
        else:
            key = ("target", change.operation, change.card_id)
        if key in seen:
            raise CardRefusedError("chat.changes.error.twice")
        seen.add(key)


def _keeps_plan(changes: Sequence[Change]) -> bool:
    """Seulement des pannes ou des machines réparées, sans demande de plan : la propriétaire
    redonne elle-même le travail (ADR 0056)."""
    return all(isinstance(c, MachineChange) and not c.replan for c in changes)


def _new_plan(lot: _Lot, *, keep: bool, min_batches: int) -> Plan:
    session, at, actor, locale = lot.session, lot.at, lot.actor, lot.locale
    if keep:
        try:
            return copy_followed_plan(
                session, at=at, min_batches=min_batches, actor=actor, locale=locale
            )
        except PlanRefusedError as err:
            raise CardRefusedError("plan.refused", violations=err.violations) from err
    decision = plan_by_code(session, at=at, min_batches=min_batches, actor=actor, locale=locale)
    if decision.plan is None:
        raise CardRefusedError(
            f"plan.error.{decision.error}" if decision.error else "plan.refused",
            violations=decision.violations,
        )
    return decision.plan


def apply_changes(
    session: Session,
    shop: ShopGateway,
    changes: Sequence[Change],
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str,
) -> AppliedLot:
    """Applique tout dans la transaction de l'appelant, plan proposé compris : il la garde ou
    l'annule. `CardRefusedError` : un seul changement refusé refuse le lot."""
    _no_repeat(changes)
    with order_errors():
        checked = _CheckedShop(shop, changes)
    followed, waiting = current_plan(session), pending_plan(session)
    before = {a.card_id: a.worker.code for a in followed.assignments} if followed else {}
    lot = _Lot(session, checked, at, actor, locale, min_batches, worker_names(session))
    # Les placements en dernier : une machine réparée d'abord, une panne avant d'en changer.
    for change in sorted(changes, key=lambda c: isinstance(c, PlacementChange)):
        try:
            getattr(lot, change.type)(change)
        except (CorrectionError, BlockageError, MachineError, PunchRefusedError) as err:
            raise CardRefusedError(err.key) from err
    keep = followed is not None and _keeps_plan(changes)
    if keep:
        idle = {w.code for w in without_task(session, at)}
        lot.effects += [
            lot.t("effect.no_task", worker=lot.names[c]) for c in lot.freed if c in idle
        ]
    plan = _new_plan(lot, keep=keep, min_batches=min_batches)
    session.refresh(plan)
    result = _result(lot, plan, before, had_plan=followed is not None)
    if waiting is not None:
        result.effects.append(lot.t("effect.waiting_plan"))
    return AppliedLot(
        result=result,
        plan=plan,
        previous_plan_id=followed.id if followed else None,
        undo=lot.undo,
    )


def _result(lot: _Lot, plan: Plan, before: dict[int, str], *, had_plan: bool) -> LotResult:
    def line(card: Card, **more: Any) -> LotLine:
        new = lot.new_orders.index(card.order_id) + 1 if card.order_id in lot.new_orders else None
        return LotLine(
            card_id=None if new else card.id,
            order_id=None if new else card.order_id,
            new_order=new,
            sku=card.variant.sku if card.variant else "",
            operation=card.operation.name if card.operation else None,
            **more,
        )

    assigned = [
        line(
            a.card,
            worker_code=a.worker.code,
            changed=had_plan and before.get(a.card_id) != a.worker.code,
        )
        for a in sorted(plan.assignments, key=lambda a: (a.worker.code, a.position))
    ]
    unassigned = [
        line(
            lot.session.get_one(Card, u["card_id"]),
            reason=u["reason"],
            changed=u["card_id"] in before,
        )
        for u in plan.unassigned
    ]
    moved = sum(1 for c in assigned if c.changed and c.card_id in before)
    lost = sum(1 for c in unassigned if c.changed)
    effects = list(lot.effects)
    if moved:
        effects.append(lot.t("effect.moved", count=moved))
    if lost:
        effects.append(lot.t("effect.lost", count=lost))
    return LotResult(
        facts=lot.facts,
        effects=effects,
        alerts=list(plan.alerts),
        assigned=assigned,
        unassigned=unassigned,
    )


def confirm_changes(
    session: Session,
    shop: ShopGateway,
    card: ChatCard,
    draft: ChangesDraft,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str,
) -> None:
    """Applique le lot et valide son plan, seulement s'il donne encore ce qui a été montré."""
    lot = apply_changes(
        session,
        shop,
        draft.changes,
        at=at,
        min_batches=min_batches,
        actor=actor,
        locale=locale,
    )
    if not lot.result.same_as(draft.result):
        raise StaleChangesError
    validate_plan(session, lot.plan, at=at, min_batches=min_batches, actor=actor)
    record_event(
        session,
        kind=APPLIED,
        entity="chat_card",
        entity_id=card.id,
        actor=actor,
        payload={
            "plan_id": lot.plan.id,
            "previous_plan_id": lot.previous_plan_id,
            "undo": lot.undo,
        },
    )


# Annuler en bloc -------------------------------------------------------------------------------
def _applied(session: Session, card_id: int) -> dict[str, Any] | None:
    event = (
        session.query(Event)
        .filter_by(kind=APPLIED, entity="chat_card", entity_id=card_id)
        .one_or_none()
    )
    return event.payload if event is not None else None


def can_undo(session: Session, card_id: int) -> bool:
    """Le plan du lot est toujours le plan suivi. Le reste se vérifie au moment d'annuler."""
    applied, followed = _applied(session, card_id), current_plan(session)
    return applied is not None and followed is not None and applied["plan_id"] == followed.id


def undo_changes(
    session: Session,
    card_id: int,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str,
) -> Decision | None:
    """Défait tout, du dernier changement au premier, par de nouvelles lignes au journal. Le plan
    d'avant revient s'il passe encore la vérification ; sinon le code en propose un nouveau, que
    l'appelant montre. `CardRefusedError` : quelque chose a avancé, rien ne doit être gardé."""
    if not can_undo(session, card_id):
        raise CardRefusedError("chat.changes.error.undo_plan")
    applied = _applied(session, card_id)
    assert applied is not None
    reason = translate(locale, "chat.changes.undo_reason")
    for entry in reversed(applied["undo"]):
        try:
            _undo_one(session, entry, at=at, actor=actor, reason=reason)
        except (CorrectionError, BlockageError, UnknownWorkerError, ValueError) as err:
            raise CardRefusedError("chat.changes.error.undo_moved") from err
    session.flush()
    lot_plan = session.get_one(Plan, applied["plan_id"])
    previous_id = applied["previous_plan_id"]
    previous = session.get(Plan, previous_id) if previous_id is not None else None
    if previous is not None and restore_plan(
        session, previous, at=at, min_batches=min_batches, actor=actor
    ):
        return None
    lot_plan.status = PlanStatus.SUPERSEDED
    session.flush()
    return plan_by_code(session, at=at, min_batches=min_batches, actor=actor, locale=locale)


def _undo_one(
    session: Session, entry: dict[str, Any], *, at: datetime, actor: str, reason: str
) -> None:
    kind = entry["type"]
    if kind == "presence":
        _cancel_last_punch(session, entry["punch_id"], reason=reason, actor=actor)
    elif kind == "machine":
        _undo_machine(session, entry, actor=actor, reason=reason)
    elif kind == "placement":
        machine = session.get_one(Machine, entry["machine_id"])
        worker = find_worker(session, entry["worker"]) if entry["worker"] else None
        if machine.worker is not worker:
            raise ValueError("someone else is there")
        if entry["left"] is not None:
            left = session.get_one(Machine, entry["left"])
            _put_back(session, left, worker, actor=actor)
        else:
            place_worker(session, machine, None, actor=actor)
        if entry["before"] is not None:
            _put_back(session, machine, find_worker(session, entry["before"]), actor=actor)
    elif kind == "urgency":
        order = session.get_one(ProductionOrder, entry["order_id"])
        if order.urgent is not entry["urgent"]:
            raise ValueError("urgency changed since")
        set_urgent(session, order, not entry["urgent"], actor=actor)
    elif kind == "order":
        cancel_order(session, session.get_one(ProductionOrder, entry["order_id"]), actor=actor)
    elif kind == "choice":
        # Un choix refait depuis par la propriétaire est le sien : on n'y touche pas.
        day = date.fromisoformat(entry["day"])
        if chosen_lots(session, day) == entry["after"]:
            restore_choice(session, day, entry["before"], actor=actor)
    elif kind == "blockage":
        close_blockage(session, session.get_one(Blockage, entry["blockage_id"]), at=at, actor=actor)
    else:
        old = session.get_one(Blockage, entry["blockage_id"])
        card = session.get(Card, old.card_id) if old.card_id is not None else None
        if card is not None and card.status in {
            CardStatus.IN_PROGRESS,
            CardStatus.DONE,
        }:
            raise ValueError("card has started")
        open_blockage(
            session,
            old.cause,
            at=at,
            actor=actor,
            operation_id=old.operation_id,
            card_id=old.card_id,
        )


def _cancel_last_punch(session: Session, punch_id: int, *, reason: str, actor: str) -> None:
    p = session.get_one(Punch, punch_id)
    last = (
        valid_punches(session)
        .filter(Punch.worker_id == p.worker_id)
        .order_by(Punch.at.desc(), Punch.id.desc())
        .first()
    )
    if last is None or last.id != p.id:
        raise ValueError("she has punched since")
    cancel_punch(session, p.id, reason=reason, actor=actor)


def _put_back(session: Session, machine: Machine, worker: Worker | None, *, actor: str) -> None:
    """Remet une ouvrière sur sa machine, sauf si une autre l'a prise ou si elle en a une autre."""
    if machine.worker is not None:
        raise ValueError("machine taken since")
    place_worker(session, machine, worker, actor=actor, even_down=True)


def _undo_machine(session: Session, entry: dict[str, Any], *, actor: str, reason: str) -> None:
    machine = session.get_one(Machine, entry["machine_id"])
    if not machine.active or (machine.down_since is not None) is not entry["down"]:
        raise ValueError("machine changed since")
    if not entry["down"]:
        set_down(session, machine, at=datetime.fromisoformat(entry["since"]), actor=actor)
        return
    set_running(session, machine, actor=actor)
    if entry.get("worker") is None:
        return
    worker = find_worker(session, entry["worker"])
    if entry["punch_id"] is not None:
        _cancel_last_punch(session, entry["punch_id"], reason=reason, actor=actor)
    for card_id in entry["paused"]:
        card = session.get_one(Card, card_id)
        if card.status is not CardStatus.TODO or started_by(session, card) != worker.id:
            raise ValueError("card has started")
        transition_card(session, card, CardStatus.PAUSED, actor=actor)
