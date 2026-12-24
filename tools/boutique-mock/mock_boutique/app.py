"""Serveur factice de la boutique, construit à partir de docs/annexes/openapi-atelier.yaml (0.3.2).

Sert à développer et tester l'atelier sans la vraie boutique. L'état est en mémoire.
Deux échanges seulement (ADR 0018) : vérifier une référence, enregistrer une entrée de stock.
Les routes /_mock/* ne font pas partie du contrat : elles servent à piloter le scénario.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt

API_KEY = os.getenv("WORKSHOP_API_KEY", "dev-key")
ARTICLE_STATUSES = ("BROUILLON", "PUBLIE", "ARCHIVE")


# ---------------------------------------------------------------- état


def _variant(article_name: str, status: str, color: tuple[str, str], size: int) -> dict:
    return {
        "article_name": article_name,
        "article_status": status,
        "color": {"code": color[0], "label": color[1]},
        "size": {"code": size, "label": str(size)},
        "on_hand": 0,
    }


def _seed() -> dict[str, dict]:
    """Références fictives : une par statut d'article, et celles de la démo."""
    return {
        "HOOD-MOL-BLEU-48": _variant(
            "Hoodie oversize", "PUBLIE", ("BLEU-POUSSIEREUX", "Bleu poussiéreux"), 48
        ),
        "PANT-CRE-NOIR-40": _variant("Pantalon droit", "BROUILLON", ("NOIR", "Noir"), 40),
        "VEST-MOL-NUIT-50": _variant("Veste", "ARCHIVE", ("BLEU-NUIT", "Bleu nuit"), 50),
        # Article de la commande urgente de la démo (docs/demo.md, étape 5).
        **{
            f"PANT-LARGE-{code}-{size}": _variant("Pantalon large", "PUBLIE", (code, label), size)
            for code, label in (("BLANC", "Blanc"), ("NOIR", "Noir"), ("BLEU", "Bleu"))
            for size in (46, 48, 50, 52, 54)
        },
    }


class Store:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.variants: dict[str, dict] = _seed()
        self.entries: dict[tuple[str, str], dict] = {}  # (sku, batch_id) -> entrée
        self.throttled = 0  # nombre de prochains appels refusés en 429
        self.retry_after = 1


S = Store()


# ---------------------------------------------------------------- erreurs RFC 7807


class ProblemError(Exception):
    def __init__(
        self,
        status: int,
        title: str,
        detail: str | None = None,
        errors: list[dict] | None = None,
        headers: dict[str, str] | None = None,
    ):
        self.status, self.title, self.detail = status, title, detail
        self.errors, self.headers = errors, headers


def problem(
    status: int,
    title: str,
    detail: str | None = None,
    errors: list[dict] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {"type": "about:blank", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    return JSONResponse(
        body, status_code=status, media_type="application/problem+json", headers=headers
    )


def loc_to_path(loc: tuple) -> str:
    path = ""
    for part in loc:
        if part in ("body", "query", "header", "path"):
            continue
        path += f"[{part}]" if isinstance(part, int) else (("." if path else "") + str(part))
    return path


app = FastAPI(title="Boutique (serveur factice)", version="0.3.2")


@app.exception_handler(ProblemError)
async def _problem_error(_: Request, exc: ProblemError):
    return problem(exc.status, exc.title, exc.detail, exc.errors, exc.headers)


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError):
    errors = []
    for e in exc.errors():
        item: dict[str, Any] = {
            "field": loc_to_path(tuple(e["loc"])) or "body",
            "message": e["msg"],
        }
        if e["type"] != "missing" and not isinstance(e.get("input"), (dict, list)):
            item["rejected_value"] = e.get("input")
        errors.append(item)
    return problem(422, "Données invalides", errors=errors)


def require_key(authorization: str | None = Header(None)) -> None:
    if not authorization or not authorization.startswith("Bearer ") or authorization[7:] != API_KEY:
        raise ProblemError(401, "Non authentifié")


def rate_limit() -> None:
    """Débit par clé (0.3.1) : piloté par /_mock/throttle ; rien n'est enregistré en 429."""
    if S.throttled > 0:
        S.throttled -= 1
        raise ProblemError(429, "Trop de requêtes", headers={"Retry-After": str(S.retry_after)})


GUARDS = [Depends(require_key), Depends(rate_limit)]


# ---------------------------------------------------------------- modèles d'entrée


class StockEntry(BaseModel):
    quantity: StrictInt = Field(ge=1)
    # 0.3.2 : au moins un caractère non blanc (recherche, pas correspondance totale).
    batch_id: str = Field(min_length=1, max_length=128, pattern=r"\S")
    entered_at: datetime


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------- routes du contrat


@app.get("/api/workshop/variants/{sku}", dependencies=GUARDS)
def get_variant(sku: str):
    variant = S.variants.get(sku)
    if variant is None:
        raise ProblemError(404, "SKU inconnu", detail=sku)
    return {"sku": sku, **{k: v for k, v in variant.items() if k != "on_hand"}}


@app.post("/api/workshop/stock/{sku}/entries", dependencies=GUARDS)
def add_stock_entry(sku: str, entry: StockEntry):
    # Article archivé : entrée acceptée (0.3.0).
    if sku not in S.variants:
        raise ProblemError(404, "SKU inconnu", detail=sku)
    key = (sku, entry.batch_id)
    entered = iso(
        entry.entered_at if entry.entered_at.tzinfo else entry.entered_at.replace(tzinfo=UTC)
    )
    existing = S.entries.get(key)
    if existing:
        if existing["quantity"] != entry.quantity or existing["entered_at"] != entered:
            raise ProblemError(409, "Entrée déjà enregistrée pour ce lot avec d'autres valeurs")
        return JSONResponse(
            {"sku": sku, "batch_id": entry.batch_id, "quantity": entry.quantity, "applied": False}
        )
    S.entries[key] = {"quantity": entry.quantity, "entered_at": entered}
    S.variants[sku]["on_hand"] += entry.quantity
    return JSONResponse(
        {"sku": sku, "batch_id": entry.batch_id, "quantity": entry.quantity, "applied": True},
        status_code=201,
    )


# ---------------------------------------------------------- pilotage du scénario (hors contrat)


class MockVariantIn(BaseModel):
    sku: str = Field(min_length=1)
    article_name: str = Field(min_length=1)
    article_status: str = Field(pattern="^(BROUILLON|PUBLIE|ARCHIVE)$")
    color_code: str = "NOIR"
    color_label: str = "Noir"
    size: StrictInt = 48


class MockThrottleIn(BaseModel):
    count: StrictInt = Field(ge=0)
    retry_after: StrictInt = Field(1, ge=0)


@app.post("/_mock/reset")
def mock_reset():
    S.reset()
    return {"reset": True}


@app.post("/_mock/variants")
def mock_add_variant(body: MockVariantIn):
    S.variants[body.sku] = _variant(
        body.article_name, body.article_status, (body.color_code, body.color_label), body.size
    )
    return {"sku": body.sku}


@app.get("/_mock/stock/{sku}")
def mock_stock(sku: str):
    if sku not in S.variants:
        raise ProblemError(404, "SKU inconnu", detail=sku)
    return {"sku": sku, "on_hand": S.variants[sku]["on_hand"]}


@app.post("/_mock/throttle")
def mock_throttle(body: MockThrottleIn):
    S.throttled, S.retry_after = body.count, body.retry_after
    return {"throttled": S.throttled, "retry_after": S.retry_after}
