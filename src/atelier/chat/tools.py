"""Outils du chat (ADR 0025). Lecture : réponse tout de suite, sans prénom. Proposition :
aucune donnée de l'atelier ne change, le code contrôle puis prépare une carte de confirmation.
"""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from atelier.clock import workshop_day
from atelier.home import order_decision
from atelier.i18n import translate
from atelier.models import Article, ChatCardKind, OrderStatus, ProductionOrder
from atelier.names import contains_worker_name
from atelier.orders import UnknownSkuError, get_tech_sheet, verify_quantities
from atelier.planning.service import build_snapshot, current_plan, pending_plan
from atelier.shipments import finished_pieces
from atelier.shop import ShopGateway, ShopUnavailableError

DONE_ORDERS = 10  # ordres terminés montrés à l'agent, les plus récents


class _Draft(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OrderLineDraft(_Draft):
    sku: str = Field(min_length=1, max_length=64)
    quantity: int = Field(gt=0)


class OrderDraft(_Draft):
    article_id: int
    lines: list[OrderLineDraft] = Field(min_length=1)
    due_date: date
    urgent: bool


class LaunchDraft(_Draft):
    order_id: int


Draft = OrderDraft | LaunchDraft
DRAFTS: dict[ChatCardKind, type[OrderDraft] | type[LaunchDraft]] = {
    ChatCardKind.ORDER: OrderDraft,
    ChatCardKind.LAUNCH: LaunchDraft,
}


def kind_of(draft: Draft) -> ChatCardKind:
    return ChatCardKind.ORDER if isinstance(draft, OrderDraft) else ChatCardKind.LAUNCH


class CardRefusedError(ValueError):
    """Proposition refusée par le code ; `key` est la clé du message dans le catalogue.
    `transient` : la même carte peut réussir plus tard (boutique injoignable)."""

    def __init__(self, key: str, *, transient: bool = False, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params
        self.transient = transient


@contextmanager
def order_errors() -> Iterator[None]:
    """Erreurs du service des ordres -> mêmes messages que le formulaire."""
    try:
        yield
    except CardRefusedError:
        raise
    except UnknownSkuError as err:
        raise CardRefusedError("form.error.unknown_sku", skus=", ".join(err.skus)) from err
    except ShopUnavailableError as err:
        raise CardRefusedError("form.error.shop_unavailable", transient=True) from err
    except ValueError as err:
        raise CardRefusedError("form.error.sku_article") from err


def order_request(
    session: Session, draft: OrderDraft, today: date
) -> tuple[Article, dict[str, int]]:
    article = session.get(Article, draft.article_id)
    if article is None:
        raise CardRefusedError("form.error.article")
    quantities = {line.sku.strip(): line.quantity for line in draft.lines}
    if len(quantities) != len(draft.lines) or "" in quantities:
        raise CardRefusedError("form.error.sku_line")
    if draft.due_date < today:
        raise CardRefusedError("chat.card.error.past_due")
    return article, quantities


def launch_request(session: Session, draft: LaunchDraft) -> ProductionOrder:
    order = session.get(ProductionOrder, draft.order_id)
    if order is None:
        raise CardRefusedError("chat.card.error.order")
    if order.status is not OrderStatus.DRAFT or not order.steps:
        raise CardRefusedError("form.error.launch")
    return order


class ChatToolbox:
    """Outils d'un message. `draft` est la proposition acceptée par le code, s'il y en a une."""

    def __init__(
        self,
        factory: Callable[[], Session],
        shop: ShopGateway,
        *,
        at: datetime,
        min_batches: int,
        locale: str,
    ) -> None:
        self._factory = factory
        self._shop = shop
        self._at = at
        self._min_batches = min_batches
        self._locale = locale
        self.draft: Draft | None = None
        self._reads: dict[str, Callable[[Session], Any]] = {
            "list_articles": self._articles,
            "list_orders": self._orders,
            "list_workers": lambda s: self._snapshot(s)["workers"],
            "list_cards": lambda s: self._snapshot(s)["cards"],
            "get_plan": self._plan,
        }

    def run(self, name: str, payload: dict[str, Any]) -> tuple[str, bool]:
        """Réponse de l'outil et « est une erreur ». Une session courte par appel."""
        with self._factory() as session:
            if name in self._reads:
                return json.dumps(self._reads[name](session), ensure_ascii=False), False
            try:
                if name == "propose_order":
                    return self._propose(session, OrderDraft.model_validate(payload))
                if name == "propose_launch":
                    return self._propose(session, LaunchDraft.model_validate(payload))
            except ValidationError:
                return translate(self._locale, "chat.card.error.input"), True
            except CardRefusedError as err:
                return translate(self._locale, err.key, **err.params), True
        return "Outil inconnu.", True

    def _propose(self, session: Session, draft: Draft) -> tuple[str, bool]:
        if self.draft is not None:
            return "Une seule carte par réponse : la suite après sa confirmation.", True
        if isinstance(draft, OrderDraft):
            with order_errors():
                article, quantities = order_request(session, draft, workshop_day(self._at))
                verify_quantities(session, self._shop, article, quantities)
        else:
            launch_request(session, draft)
        self.draft = draft
        return "Carte préparée, pas encore enregistrée : la propriétaire doit la confirmer.", False

    # Lecture ----------------------------------------------------------------------------
    def _name(self, session: Session, article: Article) -> str | None:
        """Nom d'article, sauf s'il contient un prénom d'ouvrière (ADR 0022)."""
        return None if contains_worker_name(session, article.name) else article.name

    def _snapshot(self, session: Session) -> dict[str, Any]:
        snapshot = build_snapshot(session, self._at, min_batches=self._min_batches)
        return snapshot.model_dump(mode="json")

    def _articles(self, session: Session) -> list[dict[str, Any]]:
        rows = []
        for article in session.query(Article).order_by(Article.name, Article.id):
            sheet = get_tech_sheet(session, article)
            rows.append(
                {
                    "article_id": article.id,
                    "name": self._name(session, article),
                    "known_skus": sorted(v.sku for v in article.variants),
                    "operations": [s.operation.code for s in sheet.steps] if sheet else [],
                }
            )
        return rows

    def _orders(self, session: Session) -> list[dict[str, Any]]:
        query = session.query(ProductionOrder).order_by(
            ProductionOrder.due_date, ProductionOrder.id
        )
        open_orders = query.filter(ProductionOrder.status != OrderStatus.DONE).all()
        done = query.filter(ProductionOrder.status == OrderStatus.DONE).all()
        rows = []
        for order in [*open_orders, *done[-DONE_ORDERS:]]:
            decision = order_decision(session, order)
            rows.append(
                {
                    "order_id": order.id,
                    "article_id": order.article_id,
                    "article": self._name(session, order.article),
                    "status": order.status.value,
                    "urgent": order.urgent,
                    "due_date": order.due_date.isoformat(),
                    "lines": [
                        {"sku": line.variant.sku, "quantity": line.quantity} for line in order.lines
                    ],
                    "pieces_ready": sum(finished_pieces(session, order).values()),
                    "pieces_ordered": sum(line.quantity for line in order.lines),
                    "waiting_for_owner": decision.kind if decision else None,
                }
            )
        return rows

    def _plan(self, session: Session) -> dict[str, Any]:
        plan = current_plan(session)
        followed = None
        if plan is not None:
            followed = [
                {"card_id": a.card_id, "worker_code": a.worker.code, "position": a.position}
                for a in plan.assignments
            ]
        return {
            "followed_plan": followed,
            "new_plan_waiting_for_owner": pending_plan(session) is not None,
        }
