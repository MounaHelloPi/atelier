"""Interface vers la boutique : deux échanges seulement (ADR 0018).

Le reste de l'atelier ne dépend que de `ShopGateway`. L'adaptateur HTTP sera
branché quand la copie du contrat sera mise à jour (ticket de la boutique).
"""

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class ShopUnavailableError(RuntimeError):
    """La boutique ne répond pas : l'envoi reste en attente, à rejouer."""


class StockEntryConflictError(RuntimeError):
    """Même identifiant d'envoi, contenu différent."""


class SkuCheck(BaseModel):
    model_config = ConfigDict(frozen=True)
    sku: str
    exists: bool
    status: str | None = None


class StockLine(BaseModel):
    model_config = ConfigDict(frozen=True)
    sku: str = Field(min_length=1)
    quantity: int = Field(gt=0)


class StockEntry(BaseModel):
    model_config = ConfigDict(frozen=True)
    batch_id: str = Field(min_length=1)
    lines: list[StockLine] = Field(min_length=1)


class StockEntryResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    batch_id: str
    created: bool


class ShopGateway(Protocol):
    def check_sku(self, sku: str) -> SkuCheck: ...

    def send_stock_entry(self, entry: StockEntry) -> StockEntryResult: ...


class FakeShop:
    """Adaptateur factice, pour le développement et les tests."""

    def __init__(self, skus: dict[str, str]) -> None:
        self.skus = dict(skus)
        self.available = True
        self.entries: dict[str, StockEntry] = {}
        self.stock: dict[str, int] = {}

    def _ensure_up(self) -> None:
        if not self.available:
            raise ShopUnavailableError("shop unavailable")

    def check_sku(self, sku: str) -> SkuCheck:
        self._ensure_up()
        status = self.skus.get(sku)
        return SkuCheck(sku=sku, exists=status is not None, status=status)

    def send_stock_entry(self, entry: StockEntry) -> StockEntryResult:
        self._ensure_up()
        known = self.entries.get(entry.batch_id)
        if known is not None:
            if known != entry:
                raise StockEntryConflictError(entry.batch_id)
            return StockEntryResult(batch_id=entry.batch_id, created=False)
        self.entries[entry.batch_id] = entry
        for line in entry.lines:
            self.stock[line.sku] = self.stock.get(line.sku, 0) + line.quantity
        return StockEntryResult(batch_id=entry.batch_id, created=True)
