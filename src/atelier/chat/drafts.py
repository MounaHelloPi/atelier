"""Brouillon d'ordre et refus : communs aux cartes du chat et au lot de changements (ADR 0039)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from atelier.models import Article
from atelier.orders import UnknownSkuError
from atelier.planning.schemas import Violation
from atelier.shop import ShopUnavailableError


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


class CardRefusedError(ValueError):
    """Proposition refusée par le code ; `key` est la clé du message dans le catalogue.
    `transient` : la même carte peut réussir plus tard (boutique injoignable).
    `violations` : raisons du refus d'un plan."""

    def __init__(
        self,
        key: str,
        *,
        transient: bool = False,
        violations: list[Violation] | None = None,
        **params: object,
    ) -> None:
        super().__init__(key)
        self.violations = violations or []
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
