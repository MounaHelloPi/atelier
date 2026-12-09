"""Interface vers la boutique : deux échanges seulement (ADR 0018).

Le reste de l'atelier ne dépend que de `ShopGateway`. La forme suit la copie du
contrat 0.3.2 (`docs/annexes/openapi-atelier.yaml`) : vérifier une référence
(`getWorkshopVariant`) et une entrée de stock par SKU, idempotente par (`sku`, `batch_id`)
(`addWorkshopStockEntry`). Deux adaptateurs : `FakeShop` en mémoire, `HttpShop` pour la
vraie boutique ou son serveur factice (`tools/boutique-mock`).
"""

from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field


class ShopUnavailableError(RuntimeError):
    """La boutique ne répond pas : l'envoi reste en attente, à rejouer."""


class ShopRateLimitedError(ShopUnavailableError):
    """Débit de la clé dépassé (429) : rien n'est enregistré, rejouer après `retry_after` s."""

    def __init__(self, retry_after: int | None) -> None:
        super().__init__(f"rate limited, retry after {retry_after}")
        self.retry_after = retry_after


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
    # Contrat 0.3.2 : au moins un caractère non blanc (la recherche suffit, pas d'ancre).
    batch_id: str = Field(min_length=1, max_length=128, pattern=r"\S")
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
        self._throttled = 0
        self._retry_after: int | None = None
        self.entries: dict[tuple[str, str], StockEntry] = {}
        self.stock: dict[str, int] = {}

    def throttle(self, *, count: int, retry_after: int | None) -> None:
        """Les `count` prochains appels répondent « débit dépassé » (429 du contrat)."""
        self._throttled, self._retry_after = count, retry_after

    def _ensure_up(self, sku: str | None = None) -> None:
        if self._throttled > 0:
            self._throttled -= 1
            raise ShopRateLimitedError(self._retry_after)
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


def _retry_after(response: httpx.Response) -> int | None:
    raw = response.headers.get("Retry-After", "")
    return int(raw) if raw.isdigit() else None


class HttpShop:
    """Adaptateur HTTP du contrat 0.3.2. Le client porte l'adresse et la clé (en-tête
    `Authorization`) : la clé ne passe jamais par cette classe ni par le journal.

    Réponses : 429 -> `ShopRateLimitedError` ; réseau, 401 ou autre réponse inattendue ->
    `ShopUnavailableError` (l'envoi reste en attente, la propriétaire rejoue)."""

    def __init__(self, client: httpx.Client) -> None:
        self.client = client

    @classmethod
    def connect(cls, base_url: str, api_key: str, *, timeout: float = 10.0) -> "HttpShop":
        return cls(
            httpx.Client(
                base_url=base_url,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=timeout,
            )
        )

    def _send(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        try:
            response = self.client.request(method, path, **kwargs)  # type: ignore[arg-type]
        except httpx.HTTPError as exc:
            raise ShopUnavailableError(type(exc).__name__) from exc
        if response.status_code == 429:
            raise ShopRateLimitedError(_retry_after(response))
        return response

    @staticmethod
    def _path(sku: str) -> str:
        return quote(sku, safe="")

    def check_sku(self, sku: str) -> SkuCheck:
        response = self._send("GET", f"/api/workshop/variants/{self._path(sku)}")
        if response.status_code == 404:
            return SkuCheck(sku=sku, exists=False)
        if response.status_code != 200:
            raise ShopUnavailableError(f"unexpected status {response.status_code}")
        return SkuCheck(sku=sku, exists=True, status=response.json()["article_status"])

    def add_stock_entry(self, sku: str, entry: StockEntry) -> StockEntryResult:
        at = entry.entered_at if entry.entered_at.tzinfo else entry.entered_at.replace(tzinfo=UTC)
        body = {
            "quantity": entry.quantity,
            "batch_id": entry.batch_id,
            # Heures stockées en UTC sans fuseau (ADR 0020) : envoyées avec « Z » explicite.
            "entered_at": at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        }
        response = self._send("POST", f"/api/workshop/stock/{self._path(sku)}/entries", json=body)
        if response.status_code == 404:
            raise ShopSkuNotFoundError(sku)
        if response.status_code == 409:
            raise StockEntryConflictError(f"{sku}/{entry.batch_id}")
        if response.status_code not in (200, 201):
            raise ShopUnavailableError(f"unexpected status {response.status_code}")
        return StockEntryResult.model_validate(response.json())
