"""Interface vers la boutique : deux échanges seulement (ADR 0018).

Le reste de l'atelier ne dépend que de `ShopGateway`. La forme suit la copie du
contrat (`docs/annexes/openapi-atelier.yaml`, `addWorkshopStockEntry`) : une entrée
par SKU, idempotente par (`sku`, `batch_id`). L'adaptateur HTTP sera branché quand
la copie du contrat sera mise à jour (ticket de la boutique).
"""

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class ShopUnavailableError(RuntimeError):
    """La boutique ne répond pas : l'envoi reste en attente, à rejouer."""


class ShopSkuNotFoundError(LookupError):
    """SKU inconnu de la boutique (404)."""


class StockEntryConflictError(RuntimeError):
    """Même (`sku`, `batch_id`) déjà enregistré avec une autre quantité ou date (409)."""


class SkuCheck(BaseModel):
    model_config = ConfigDict(frozen=True)
    sku: str
    exists: bool
    status: str | None = None


class StockEntry(BaseModel):
    model_config = ConfigDict(frozen=True)
    quantity: int = Field(ge=1)
    batch_id: str = Field(min_length=1, max_length=128)
    entered_at: datetime


class StockEntryResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    sku: str
    batch_id: str
    quantity: int
    applied: bool


class ShopGateway(Protocol):
    def check_sku(self, sku: str) -> SkuCheck: ...

    def add_stock_entry(self, sku: str, entry: StockEntry) -> StockEntryResult: ...


class FakeShop:
    """Adaptateur factice, même comportement que le contrat, pour le développement et les tests."""

    def __init__(self, skus: dict[str, str]) -> None:
        self.skus = dict(skus)
        self.available = True
        self.fail_on_skus: set[str] = set()
        self.entries: dict[tuple[str, str], StockEntry] = {}
        self.stock: dict[str, int] = {}

    def _ensure_up(self, sku: str | None = None) -> None:
        if not self.available or sku in self.fail_on_skus:
            raise ShopUnavailableError("shop unavailable")

    def check_sku(self, sku: str) -> SkuCheck:
        self._ensure_up()
        status = self.skus.get(sku)
        return SkuCheck(sku=sku, exists=status is not None, status=status)

    def add_stock_entry(self, sku: str, entry: StockEntry) -> StockEntryResult:
        self._ensure_up(sku)
        if sku not in self.skus:
            raise ShopSkuNotFoundError(sku)
        key = (sku, entry.batch_id)
        known = self.entries.get(key)
        if known is not None:
            if known != entry:
                raise StockEntryConflictError(f"{sku}/{entry.batch_id}")
            return StockEntryResult(
                sku=sku, batch_id=entry.batch_id, quantity=entry.quantity, applied=False
            )
        self.entries[key] = entry
        self.stock[sku] = self.stock.get(sku, 0) + entry.quantity
        return StockEntryResult(
            sku=sku, batch_id=entry.batch_id, quantity=entry.quantity, applied=True
        )
