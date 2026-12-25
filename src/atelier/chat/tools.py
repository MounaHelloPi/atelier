"""Outils du chat (ADR 0025). Lecture : réponse tout de suite. Proposition :
aucune donnée de l'atelier ne change, le code contrôle puis prépare une carte de confirmation.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import Field, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session

from atelier.chat.changes import (
    ChangesDraft,
    ChangesRequest,
    apply_changes,
    find_skus,
)
from atelier.chat.drafts import CardRefusedError, OrderDraft, _Draft, order_errors, order_request
from atelier.clock import workshop_day
from atelier.cutting import CuttingRefusedError, propose_batch_sizes, record_cut
from atelier.db import trial
from atelier.home import order_decision
from atelier.i18n import translate
from atelier.machines import knows_work, machines
from atelier.models import (
    CLOSED_ORDERS,
    Article,
    Card,
    CardKind,
    CardStatus,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    Operation,
    OrderStatus,
    Plan,
    ProductionOrder,
    Skill,
    Worker,
)
from atelier.names import codes_named, worker_names
from atelier.orders import StepInput, get_tech_sheet, verify_quantities
from atelier.planning.incidents import IncidentError, check_text
from atelier.planning.schemas import CODE_ONLY, NO_WISH, Wishes
from atelier.planning.service import (
    build_snapshot,
    current_plan,
    pending_plan,
    unknown_in,
    was_edited,
)
from atelier.shipments import (
    ShipmentChoice,
    ShipmentRefusedError,
    good_pieces,
    validate_shipment,
)
from atelier.shop import ShopGateway

DONE_ORDERS = 10  # ordres terminés montrés à l'agent, les plus récents
ONE_PROPOSAL = "Une seule carte ou demande de plan par réponse : la suite après elle."


class LaunchDraft(_Draft):
    order_id: int


class IncidentDraft(_Draft):
    description: str = Field(max_length=1000)


class PlanDraft(_Draft):
    plan_id: int


class PlanRequest(_Draft):
    """Plan à demander après la réponse : il devient une carte si le code l'accepte."""


class RefusalRequest(_Draft):
    """Ce qui ne va pas dans le plan proposé, traduit par l'agent (ADR 0055) : les demandes de
    l'écran « Refuser ce plan », rien d'autre."""

    first_orders: list[int] = Field(max_length=20)
    spared_workers: list[str] = Field(max_length=20)
    same_worker: bool

    @field_validator("spared_workers")
    @classmethod
    def _codes(cls, codes: list[str]) -> list[str]:
        return [code.strip() for code in codes]


@dataclass(frozen=True)
class PlanRefusal:
    """Refus à enregistrer après la réponse : ce plan-là, et ce que le suivant doit respecter."""

    plan_id: int
    wish: Wishes


class SkuSearch(_Draft):
    article_id: int
    colors: list[str] = Field(min_length=1, max_length=20)
    sizes: list[str] = Field(min_length=1, max_length=20)


class SkillsDraft(_Draft):
    """Changement des compétences d'une ouvrière (tâche 3.6) : ce qui change seulement, pour
    qu'un oubli de l'agent ne retire rien. `can_cut` : None, la coupe ne change pas."""

    worker_code: str = Field(min_length=1, max_length=32)
    add_operations: list[str] = Field(max_length=50)
    remove_operations: list[str] = Field(max_length=50)
    can_cut: bool | None

    @field_validator("worker_code")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("add_operations", "remove_operations")
    @classmethod
    def _codes(cls, codes: list[str]) -> list[str]:
        return sorted({code.strip() for code in codes if code.strip()})

    @model_validator(mode="after")
    def _apart(self) -> "SkillsDraft":
        if set(self.add_operations) & set(self.remove_operations):
            raise ValueError("operation both added and removed")
        return self


def _stripped(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("empty text")
    return value


class OperationDraft(_Draft):
    code: str = Field(max_length=32)
    name: str = Field(max_length=200)

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        return _stripped(value).upper()

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _stripped(value)


class ArticleDraft(_Draft):
    name: str = Field(max_length=200)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _stripped(value)


class SheetStepDraft(_Draft):
    operation: str = Field(min_length=1, max_length=32)
    seconds_per_piece: int = Field(gt=0, le=86400)


class SheetDraft(_Draft):
    """Fiche technique complète, dans l'ordre ; `instructions` : None, la consigne ne change
    pas."""

    article_id: int
    instructions: str | None = Field(max_length=2000)
    steps: list[SheetStepDraft] = Field(min_length=1, max_length=30)


class CutDraft(_Draft):
    """Quantité coupée d'une coupe finie ; `batch_sizes` : None, le code propose les lots (la
    carte garde alors sa proposition)."""

    card_id: int
    cut_quantity: int = Field(gt=0)
    batch_sizes: list[int] | None = Field(max_length=200)


class ShipmentDraft(_Draft):
    """Envoi en stock de toutes les pièces prêtes d'un ordre, comme le bouton de l'ordre."""

    order_id: int


Draft = (
    OrderDraft
    | LaunchDraft
    | IncidentDraft
    | PlanDraft
    | SkillsDraft
    | OperationDraft
    | ArticleDraft
    | SheetDraft
    | CutDraft
    | ShipmentDraft
    | ChangesDraft
)
DRAFTS: dict[ChatCardKind, type[Draft]] = {
    ChatCardKind.ORDER: OrderDraft,
    ChatCardKind.LAUNCH: LaunchDraft,
    ChatCardKind.INCIDENT: IncidentDraft,
    ChatCardKind.PLAN: PlanDraft,
    ChatCardKind.SKILLS: SkillsDraft,
    ChatCardKind.OPERATION: OperationDraft,
    ChatCardKind.ARTICLE: ArticleDraft,
    ChatCardKind.SHEET: SheetDraft,
    ChatCardKind.CUT: CutDraft,
    ChatCardKind.SHIPMENT: ShipmentDraft,
    ChatCardKind.CHANGES: ChangesDraft,
}


# Outils de proposition de la tâche 3.6 : un outil, un brouillon.
PROPOSALS: dict[str, type[Draft]] = {
    "propose_skills": SkillsDraft,
    "propose_operation": OperationDraft,
    "propose_article": ArticleDraft,
    "propose_sheet": SheetDraft,
    "propose_cut": CutDraft,
    "propose_shipment": ShipmentDraft,
}


def kind_of(draft: Draft) -> ChatCardKind:
    return next(kind for kind, model in DRAFTS.items() if isinstance(draft, model))


def launch_request(session: Session, draft: LaunchDraft) -> ProductionOrder:
    order = session.get(ProductionOrder, draft.order_id)
    if order is None:
        raise CardRefusedError("chat.card.error.order")
    if order.status is not OrderStatus.DRAFT or not order.steps:
        raise CardRefusedError("form.error.launch")
    return order


def incident_text(draft: IncidentDraft) -> str:
    """Mêmes contrôles que l'écran des imprévus : texte présent, pas trop long."""
    try:
        return check_text(draft.description, required=True)
    except IncidentError as err:
        raise CardRefusedError(err.key) from err


def waiting_plan(session: Session, draft: PlanDraft) -> Plan:
    plan = pending_plan(session)
    if plan is None or plan.id != draft.plan_id:
        raise CardRefusedError("chat.card.error.no_plan")
    return plan


def skills_request(session: Session, draft: SkillsDraft) -> tuple[Worker, set[int], bool]:
    """Ouvrière, opérations et coupe après le changement. Refusé s'il ne change rien : les
    compétences ont pu changer à l'écran entre la proposition et la confirmation."""
    worker = session.query(Worker).filter_by(code=draft.worker_code).one_or_none()
    if worker is None or not worker.active:
        raise CardRefusedError("chat.card.error.worker")
    codes = [*draft.add_operations, *draft.remove_operations]
    ids = {op.code: op.id for op in session.query(Operation).filter(Operation.code.in_(codes))}
    if unknown := [code for code in codes if code not in ids]:
        raise CardRefusedError("chat.card.error.operation", codes=", ".join(unknown))
    before = {s.operation_id for s in session.query(Skill).filter_by(worker_id=worker.id)}
    after = (before | {ids[c] for c in draft.add_operations}) - {
        ids[c] for c in draft.remove_operations
    }
    can_cut = worker.can_cut if draft.can_cut is None else draft.can_cut
    if after == before and can_cut == worker.can_cut:
        raise CardRefusedError("chat.card.error.skills_unchanged")
    return worker, after, can_cut


def operation_request(session: Session, draft: OperationDraft) -> None:
    if session.query(Operation).filter_by(code=draft.code).first() is not None:
        raise CardRefusedError("chat.card.error.operation_exists", code=draft.code)


def sheet_request(session: Session, draft: SheetDraft) -> tuple[Article, str, list[StepInput]]:
    """Article, consigne et étapes de la fiche ; mêmes contrôles que l'écran de la fiche."""
    article = session.get(Article, draft.article_id)
    if article is None:
        raise CardRefusedError("form.error.article")
    codes = [step.operation for step in draft.steps]
    if len(set(codes)) != len(codes):
        raise CardRefusedError("form.error.steps")
    ids = {op.code: op.id for op in session.query(Operation).filter(Operation.code.in_(codes))}
    if unknown := [code for code in codes if code not in ids]:
        raise CardRefusedError("chat.card.error.operation", codes=", ".join(unknown))
    if draft.instructions is None:
        sheet = get_tech_sheet(session, article)
        instructions = sheet.instructions if sheet else ""
    else:
        instructions = draft.instructions.strip()
    steps = [
        StepInput(operation_id=ids[s.operation], estimated_seconds_per_piece=s.seconds_per_piece)
        for s in draft.steps
    ]
    return article, instructions, steps


def cut_card(session: Session, draft: CutDraft) -> Card:
    card = session.get(Card, draft.card_id)
    if card is None or card.kind is not CardKind.CUTTING:
        raise CardRefusedError("chat.card.error.cut")
    return card


def save_cut(session: Session, draft: CutDraft, *, batch_sizes: list[int], actor: str) -> None:
    """Même enregistrement que l'écran de la coupe : quantité coupée, lots refaits."""
    try:
        record_cut(
            session,
            cut_card(session, draft),
            draft.cut_quantity,
            batch_sizes=batch_sizes,
            default_batch_size=draft.cut_quantity,
            actor=actor,
        )
    except CuttingRefusedError as err:
        raise CardRefusedError(err.key) from err


def validate_shipment_of(
    session: Session,
    draft: ShipmentDraft,
    *,
    actor: str,
    choice: ShipmentChoice | None = None,
) -> ProductionOrder:
    """Valide l'envoi, sans rien envoyer à la boutique : l'appelant enregistre, puis envoie.
    Avec un surplus, `choice` vient du bouton de la carte, jamais de l'agent."""
    order = session.get(ProductionOrder, draft.order_id)
    if order is None:
        raise CardRefusedError("chat.card.error.order")
    try:
        validate_shipment(session, order, actor=actor, choice=choice)
    except ShipmentRefusedError as err:
        # Choix manquant : la carte attend toujours, la propriétaire clique sur un des boutons.
        transient = err.key == "shipment.error.choose"
        raise CardRefusedError(err.key, transient=transient) from err
    return order


def _with_codes(session: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """L'assistant désigne une ouvrière par son prénom ; le brouillon garde son code. Une valeur
    d'un autre type est laissée à Pydantic, qui la refuse."""
    names = worker_names(session)

    def code(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        found = codes_named(names, value)
        if not found:
            raise CardRefusedError("chat.card.error.unknown_worker", worker=value)
        if len(found) > 1:
            raise CardRefusedError(
                "chat.card.error.same_name", workers=", ".join(names[c] for c in found)
            )
        return found[0]

    def coded(item: Any) -> Any:
        if not isinstance(item, dict) or "worker" not in item:
            return item
        rest = {key: value for key, value in item.items() if key != "worker"}
        return {**rest, "worker_code": code(item["worker"])}

    payload = coded(payload)
    if isinstance(changes := payload.get("changes"), list):
        payload = {**payload, "changes": [coded(change) for change in changes]}
    if isinstance(spared := payload.get("spared_workers"), list):
        payload = {**payload, "spared_workers": [code(worker) for worker in spared]}
    return payload


class ChatToolbox:
    """Outils d'un message. `draft` est la proposition acceptée par le code, `plan_request` le
    plan à demander ou à refuser ensuite : au plus un des deux."""

    def __init__(
        self,
        factory: Callable[[], Session],
        shop: ShopGateway,
        *,
        at: datetime,
        min_batches: int,
        locale: str,
        batch_size: int,
    ) -> None:
        self._factory = factory
        self._batch_size = batch_size
        self._shop = shop
        self._at = at
        self._min_batches = min_batches
        self._locale = locale
        self.draft: Draft | None = None
        self.plan_request: PlanRequest | PlanRefusal | None = None
        self._reads: dict[str, Callable[[Session], Any]] = {
            "list_articles": self._articles,
            "list_operations": self._operations,
            "list_cuts": self._cuts,
            "list_orders": self._orders,
            "list_workers": lambda s: self._snapshot(s)["workers"],
            "list_cards": lambda s: self._snapshot(s)["cards"],
            "list_machines": self._machines,
            "get_plan": self._plan,
        }

    def run(self, name: str, payload: dict[str, Any]) -> tuple[str, bool]:
        """Réponse de l'outil et « est une erreur ». Une session courte par appel."""
        with self._factory() as session:
            if name in self._reads:
                return json.dumps(self._reads[name](session), ensure_ascii=False), False
            try:
                payload = _with_codes(session, payload)
                if name == "propose_order":
                    return self._propose(session, OrderDraft.model_validate(payload))
                if name == "propose_launch":
                    return self._propose(session, LaunchDraft.model_validate(payload))
                if name == "propose_changes":
                    return self._propose_changes(session, ChangesRequest.model_validate(payload))
                if name == "find_skus":
                    search = SkuSearch.model_validate(payload)
                    with order_errors():
                        found = find_skus(
                            session, self._shop, search.article_id, search.colors, search.sizes
                        )
                    return json.dumps(found, ensure_ascii=False), False
                if name in PROPOSALS:
                    return self._propose(session, PROPOSALS[name].model_validate(payload))
                if name == "propose_waiting_plan":
                    plan = pending_plan(session)
                    return self._propose(session, PlanDraft(plan_id=plan.id if plan else 0))
                if name == "request_plan":
                    return self._request_plan(PlanRequest.model_validate(payload))
                if name == "refuse_plan":
                    return self._refuse_plan(session, RefusalRequest.model_validate(payload))
            except ValidationError:
                return translate(self._locale, "chat.card.error.input"), True
            except CardRefusedError as err:
                return translate(self._locale, err.key, **err.params), True
        return "Outil inconnu.", True

    @property
    def has_proposal(self) -> bool:
        return self.draft is not None or self.plan_request is not None

    def _request_plan(self, request: PlanRequest) -> tuple[str, bool]:
        if self.has_proposal:
            return ONE_PROPOSAL, True
        self.plan_request = request
        return (
            "Demande notée : le plan est construit puis vérifié après ta réponse. S'il est "
            "accepté, il s'affiche dans une carte à valider ; sinon, les raisons s'affichent.",
            False,
        )

    def _refuse_plan(self, session: Session, request: RefusalRequest) -> tuple[str, bool]:
        """Contrôle la demande ; le refus et le nouveau plan se font après la réponse."""
        if self.has_proposal:
            return ONE_PROPOSAL, True
        lot = session.query(ChatCard).filter_by(
            status=ChatCardStatus.PENDING, kind=ChatCardKind.CHANGES
        )
        if lot.first() is not None:  # son plan n'existe pas encore : un autre serait refusé
            raise CardRefusedError("chat.refusal.error.lot")
        plan = pending_plan(session)
        if plan is None:
            raise CardRefusedError("chat.card.error.no_plan")
        wish = Wishes(**request.model_dump())
        if wish == NO_WISH:
            raise CardRefusedError("chat.refusal.error.empty")
        snapshot = build_snapshot(session, self._at, min_batches=self._min_batches)
        orders, workers = unknown_in(wish, snapshot)
        if orders:
            raise CardRefusedError("chat.refusal.error.order", orders=", ".join(map(str, orders)))
        if workers:
            names = worker_names(session)
            shown = ", ".join(names.get(code, code) for code in workers)
            raise CardRefusedError("chat.refusal.error.worker", workers=shown)
        if was_edited(session, plan):
            raise CardRefusedError("chat.refusal.error.edited")
        self.plan_request = PlanRefusal(plan_id=plan.id, wish=wish)
        return (
            "Refus noté : après ta réponse, le code refait un plan qui suit cette demande, et le "
            "montre dans une carte à valider. S'il ne peut pas changer, il dit pourquoi.",
            False,
        )

    def _propose_changes(self, session: Session, request: ChangesRequest) -> tuple[str, bool]:
        """Essai complet du lot, plan compris ; rien n'est gardé. L'agent reçoit ce que la carte
        montre : ce qui a été compris, les effets de bord et ce qui reste sans ouvrière."""
        if self.has_proposal:
            return ONE_PROPOSAL, True
        with trial(session):
            result = apply_changes(
                session,
                self._shop,
                request.changes,
                at=self._at,
                min_batches=self._min_batches,
                actor="chat",
                locale=self._locale,
            ).result
        self.draft = ChangesDraft(changes=request.changes, result=result)
        shown = {
            "carte": "préparée, pas encore enregistrée : la propriétaire doit la valider",
            "compris": result.facts,
            "effets": result.effects,
            "alertes": result.alerts,
            "cartes_sans_ouvriere": len(result.unassigned),
        }
        return json.dumps(shown, ensure_ascii=False), False

    def _propose(self, session: Session, draft: Draft) -> tuple[str, bool]:
        if self.has_proposal:
            return ONE_PROPOSAL, True
        if isinstance(draft, OrderDraft):
            with order_errors():
                article, quantities = order_request(session, draft, workshop_day(self._at))
                verify_quantities(session, self._shop, article, quantities)
        elif isinstance(draft, LaunchDraft):
            launch_request(session, draft)
        elif isinstance(draft, IncidentDraft):
            incident_text(draft)
        elif isinstance(draft, SkillsDraft):
            skills_request(session, draft)
        elif isinstance(draft, OperationDraft):
            operation_request(session, draft)
        elif isinstance(draft, SheetDraft):
            sheet_request(session, draft)
        elif isinstance(draft, CutDraft):
            sizes = draft.batch_sizes or propose_batch_sizes(draft.cut_quantity, self._batch_size)
            with trial(session):  # la carte montre les lots exacts
                save_cut(session, draft, batch_sizes=sizes, actor="chat")
            draft = draft.model_copy(update={"batch_sizes": sizes})
        elif isinstance(draft, ShipmentDraft):
            with trial(session):  # sans appel à la boutique
                validate_shipment_of(session, draft, actor="chat", choice=ShipmentChoice.ALL)
        elif isinstance(draft, PlanDraft):
            waiting_plan(session, draft)
        self.draft = draft
        return "Carte préparée, pas encore enregistrée : la propriétaire doit la confirmer.", False

    # Lecture ----------------------------------------------------------------------------
    def _snapshot(self, session: Session) -> dict[str, Any]:
        """Photo de l'atelier, chaque ouvrière sous son prénom (ADR 0062)."""
        snapshot = build_snapshot(session, self._at, min_batches=self._min_batches)
        # Ces champs ne servent qu'au planificateur en code : des tokens pour rien ici.
        code_only = {
            "cards": {"__all__": set(CODE_ONLY)},
            "chosen": True,
        }
        data = snapshot.model_dump(mode="json", exclude=code_only)
        names = worker_names(session)
        data["workers"] = [{"name": names[w.pop("code")], **w} for w in data["workers"]]
        for card in data["cards"]:
            card["held_by"] = names.get(card["held_by"])
        return data

    def _articles(self, session: Session) -> list[dict[str, Any]]:
        rows = []
        for article in session.query(Article).order_by(Article.name, Article.id):
            sheet = get_tech_sheet(session, article)
            rows.append(
                {
                    "article_id": article.id,
                    "name": article.name,
                    "known_skus": sorted(v.sku for v in article.variants),
                    "operations": [s.operation.code for s in sheet.steps] if sheet else [],
                    "seconds_per_piece": (
                        [s.estimated_seconds_per_piece for s in sheet.steps] if sheet else []
                    ),
                }
            )
        return rows

    def _operations(self, session: Session) -> list[dict[str, str]]:
        operations = session.query(Operation).order_by(Operation.code)
        return [{"code": op.code, "name": op.name} for op in operations]

    def _machines(self, session: Session) -> list[dict[str, Any]]:
        """Chaque machine avec son travail en clair et celles qui savent le faire : l'assistant n'a
        rien à recouper pour relier « piqueuse » à « assemblage »."""
        team = session.query(Worker).filter_by(active=True).order_by(Worker.code).all()
        cutting = translate(self._locale, "plan.cutting")
        plan = current_plan(session)
        names = worker_names(session)
        today = {use.machine_id: names[use.worker.code] for use in (plan.machines if plan else [])}
        return [
            {
                "machine_id": m.id,
                "name": m.name,
                "operation": m.operation.code if m.operation else None,
                "work": m.operation.name if m.operation else cutting,
                "cutting": m.operation is None,
                "able_workers": [names[w.code] for w in team if knows_work(session, w, m)],
                "down": m.down_since is not None,
                "worker": names[m.worker.code] if m.worker else None,
                "worker_today": today.get(m.id),
            }
            for m in machines(session)
        ]

    def _cuts(self, session: Session) -> list[dict[str, Any]]:
        """Coupes des ordres en cours : finies ou non, quantité déjà saisie."""
        cards = (
            session.query(Card)
            .join(ProductionOrder, Card.order_id == ProductionOrder.id)
            .filter(Card.kind == CardKind.CUTTING, ProductionOrder.status.not_in(CLOSED_ORDERS))
            .order_by(Card.order_id, Card.id)
        )
        return [
            {
                "card_id": card.id,
                "order_id": card.order_id,
                "article": card.order.article.name,
                "sku": card.variant.sku if card.variant else None,
                "ordered": card.quantity,
                "finished": card.status is CardStatus.DONE,
                "cut_quantity": card.cut_quantity,
            }
            for card in cards
        ]

    def _orders(self, session: Session) -> list[dict[str, Any]]:
        query = session.query(ProductionOrder).order_by(
            ProductionOrder.due_date, ProductionOrder.id
        )
        open_orders = query.filter(ProductionOrder.status.not_in(CLOSED_ORDERS)).all()
        done = query.filter(ProductionOrder.status == OrderStatus.DONE).all()
        rows = []
        for order in [*open_orders, *done[-DONE_ORDERS:]]:
            decision = order_decision(session, order)
            rows.append(
                {
                    "order_id": order.id,
                    "article_id": order.article_id,
                    "article": order.article.name,
                    "status": order.status.value,
                    "urgent": order.urgent,
                    "due_date": order.due_date.isoformat(),
                    "lines": [
                        {"sku": line.variant.sku, "quantity": line.quantity} for line in order.lines
                    ],
                    "pieces_ready": sum(good_pieces(session, order).values()),
                    "pieces_ordered": sum(line.quantity for line in order.lines),
                    "waiting_for_owner": decision.kind if decision else None,
                }
            )
        return rows

    def _plan(self, session: Session) -> dict[str, Any]:
        names = worker_names(session)

        def rows(plan: Plan) -> list[dict[str, Any]]:
            return [
                {"card_id": a.card_id, "worker": names[a.worker.code], "position": a.position}
                for a in plan.assignments
            ]

        followed, waiting = current_plan(session), pending_plan(session)
        new = None
        if waiting is not None:
            new = {
                "assignments": rows(waiting),
                "unassigned": waiting.unassigned,
                "alerts": waiting.alerts,
            }
        return {
            "followed_plan": rows(followed) if followed else None,
            "new_plan_waiting_for_owner": new,
        }
