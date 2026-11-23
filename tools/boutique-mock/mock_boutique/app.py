"""Serveur factice de la boutique, construit à partir de docs/annexes/openapi-atelier.yaml (0.2.1).

Sert à développer et tester l'atelier sans la vraie boutique. L'état est en mémoire.
Les routes /_mock/* ne font pas partie du contrat : elles servent à piloter le scénario.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt

API_KEY = os.getenv("WORKSHOP_API_KEY", "dev-key")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")  # si défini, order.created y est envoyé
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "dev-secret")
WEBHOOK_KEY_ID = os.getenv("WEBHOOK_KEY_ID", "k1")


# ---------------------------------------------------------------- état


def _seed_lists() -> dict[str, dict[Any, dict]]:
    def vals(pairs):
        return {c: {"label": label, "active": True} for c, label in pairs}

    return {
        "article_types": vals([("TOP", "Haut"), ("BOTTOM", "Bas")]),
        "colors": vals(
            [("BLEU-POUSSIEREUX", "Bleu poussiéreux"), ("NOIR", "Noir"), ("BLEU-NUIT", "Bleu nuit")]
        ),
        "materials": vals([("MOLLETON", "Molleton"), ("CREPE", "Crêpe")]),
        "cuts": vals([("OVERSIZE", "Oversize"), ("DROIT", "Droit")]),
        "occasions": vals([("QUOTIDIEN", "Quotidien"), ("TRAVAIL", "Travail")]),
        "sizes": vals([(n, str(n)) for n in range(38, 58, 2)]),
    }


class Store:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.lists = _seed_lists()
        self.idem: dict[str, dict] = {}  # Idempotency-Key -> {fp, resp}
        self.articles: dict[str, dict] = {}  # external_id -> article
        self.skus: dict[str, dict] = {}  # sku -> {article_id, variant_id, on_hand}
        self.entries: dict[tuple[str, str], dict] = {}  # (sku, batch_id) -> entrée
        self.orders: dict[str, dict] = {}
        self.counter = 0


S = Store()


# ---------------------------------------------------------------- erreurs RFC 7807


class ProblemError(Exception):
    def __init__(
        self, status: int, title: str, detail: str | None = None, errors: list[dict] | None = None
    ):
        self.status, self.title, self.detail, self.errors = status, title, detail, errors


def problem(
    status: int, title: str, detail: str | None = None, errors: list[dict] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"type": "about:blank", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def loc_to_path(loc: tuple) -> str:
    path = ""
    for part in loc:
        if part in ("body", "query", "header", "path"):
            continue
        path += f"[{part}]" if isinstance(part, int) else (("." if path else "") + str(part))
    return path


app = FastAPI(title="Boutique (serveur factice)", version="0.2.1")


@app.exception_handler(ProblemError)
async def _problem_error(_: Request, exc: ProblemError):
    return problem(exc.status, exc.title, exc.detail, exc.errors)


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


# ---------------------------------------------------------------- modèles d'entrée


class VariantDraft(BaseModel):
    sku: str = Field(min_length=1)
    size: StrictInt
    color: str = Field(min_length=1)
    price_minor: StrictInt | None = Field(None, ge=0)


class ArticleDraft(BaseModel):
    external_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str | None = None
    article_type: str = Field(min_length=1)
    material: str = Field(min_length=1)
    cut: str | None = None
    occasions: list[str] = []
    care: str | None = None
    price_minor: StrictInt = Field(ge=0)
    variants: list[VariantDraft] = Field(min_length=1)


class StockEntry(BaseModel):
    quantity: StrictInt = Field(ge=1)
    batch_id: str = Field(min_length=1, max_length=128)
    entered_at: datetime


# ---------------------------------------------------------------- utilitaires


def now() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def active(name: str) -> set:
    return {c for c, v in S.lists[name].items() if v["active"]}


def lists_payload() -> dict:
    body: dict[str, Any] = {}
    for name, values in S.lists.items():
        body[name] = [{"code": c, "label": v["label"]} for c, v in values.items() if v["active"]]
    version = '"' + hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:8] + '"'
    return {"version": version, **body}


def sign(secret: str, timestamp: str, raw_body: bytes) -> str:
    mac = hmac.new(
        secret.encode(), timestamp.encode() + b"." + raw_body, hashlib.sha256
    ).hexdigest()
    return "sha256=" + mac


def order_view(o: dict) -> dict:
    return {
        "order_id": o["order_id"],
        "number": o["number"],
        "created_at": iso(o["created_at"]),
        "updated_at": iso(o["updated_at"]),
        "status": o["status"],
        "lines": o["lines"],
    }


def encode_cursor(updated_at: datetime, order_id: str) -> str:
    return base64.urlsafe_b64encode(f"{iso(updated_at)}|{order_id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode()).decode()
        ts, order_id = raw.split("|", 1)
        return datetime.fromisoformat(ts.replace("Z", "+00:00")), order_id
    except Exception as exc:
        raise ProblemError(
            422,
            "Données invalides",
            errors=[{"field": "cursor", "rejected_value": cursor, "message": "Curseur invalide"}],
        ) from exc


# ---------------------------------------------------------------- routes du contrat


@app.get("/api/workshop/reference-lists", dependencies=[Depends(require_key)])
def reference_lists(if_none_match: str | None = Header(None)):
    payload = lists_payload()
    if if_none_match and if_none_match == payload["version"]:
        return Response(status_code=304, headers={"ETag": payload["version"]})
    return JSONResponse(payload, headers={"ETag": payload["version"]})


@app.post("/api/workshop/articles", dependencies=[Depends(require_key)])
def create_article(
    draft: ArticleDraft, idempotency_key: str | None = Header(None, alias="Idempotency-Key")
):
    if idempotency_key is None or not 16 <= len(idempotency_key) <= 128:
        raise ProblemError(
            422,
            "Données invalides",
            errors=[
                {
                    "field": "Idempotency-Key",
                    "message": "En-tête obligatoire, 16 à 128 caractères",
                    **({"rejected_value": idempotency_key} if idempotency_key is not None else {}),
                }
            ],
        )
    fingerprint = hashlib.sha256(
        json.dumps(draft.model_dump(mode="json"), sort_keys=True).encode()
    ).hexdigest()
    record = S.idem.get(idempotency_key)
    if record:
        if record["fp"] != fingerprint:
            raise ProblemError(422, "Clé d'idempotence réutilisée avec un autre corps")
        return JSONResponse(record["resp"], status_code=200)

    errors: list[dict] = []

    def check(field: str, value: Any, list_name: str) -> None:
        if value not in active(list_name):
            errors.append(
                {
                    "field": field,
                    "rejected_value": value,
                    "message": f"Code inactif ou inconnu dans la liste {list_name}",
                }
            )

    check("article_type", draft.article_type, "article_types")
    check("material", draft.material, "materials")
    if draft.cut is not None:
        check("cut", draft.cut, "cuts")
    for i, occ in enumerate(draft.occasions):
        check(f"occasions[{i}]", occ, "occasions")
    seen: set[str] = set()
    for i, v in enumerate(draft.variants):
        check(f"variants[{i}].size", v.size, "sizes")
        check(f"variants[{i}].color", v.color, "colors")
        if v.sku in S.skus or v.sku in seen:
            errors.append(
                {
                    "field": f"variants[{i}].sku",
                    "rejected_value": v.sku,
                    "message": "SKU déjà utilisé",
                }
            )
        seen.add(v.sku)
    if errors:
        raise ProblemError(422, "Données invalides", errors=errors)
    if draft.external_id in S.articles:
        raise ProblemError(409, "Article déjà existant pour cet external_id")

    S.counter += 1
    article_id = f"art-{S.counter:04d}"
    variants_out = []
    for n, v in enumerate(draft.variants, start=1):
        variant_id = f"{article_id}-v{n}"
        S.skus[v.sku] = {"article_id": article_id, "variant_id": variant_id, "on_hand": 0}
        variants_out.append({"sku": v.sku, "variant_id": variant_id})
    S.articles[draft.external_id] = {"article_id": article_id, "status": "BROUILLON"}
    response = {"article_id": article_id, "status": "BROUILLON", "variants": variants_out}
    S.idem[idempotency_key] = {"fp": fingerprint, "resp": response}
    return JSONResponse(response, status_code=201)


@app.post("/api/workshop/stock/{sku}/entries", dependencies=[Depends(require_key)])
def add_stock_entry(sku: str, entry: StockEntry):
    if sku not in S.skus:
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
    S.skus[sku]["on_hand"] += entry.quantity
    return JSONResponse(
        {"sku": sku, "batch_id": entry.batch_id, "quantity": entry.quantity, "applied": True},
        status_code=201,
    )


@app.get("/api/workshop/orders", dependencies=[Depends(require_key)])
def list_orders(since: datetime, cursor: str | None = None, limit: int = Query(100, ge=1, le=200)):
    if since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    ordered = sorted(S.orders.values(), key=lambda o: (o["updated_at"], o["order_id"]))
    rows = [o for o in ordered if o["updated_at"] >= since]
    if cursor:
        after = decode_cursor(cursor)
        rows = [o for o in rows if (o["updated_at"], o["order_id"]) > after]
    page, more = rows[:limit], len(rows) > limit
    next_cursor = (
        encode_cursor(page[-1]["updated_at"], page[-1]["order_id"]) if (page and more) else None
    )
    return {"orders": [order_view(o) for o in page], "next_cursor": next_cursor}


# ---------------------------------------------------------- pilotage du scénario (hors contrat)


class MockOrderIn(BaseModel):
    lines: list[dict]
    status: str = "new"


@app.post("/_mock/reset")
def mock_reset():
    S.reset()
    return {"reset": True}


@app.post("/_mock/orders")
def mock_create_order(body: MockOrderIn):
    S.counter += 1
    order_id = f"ord-{S.counter:04d}"
    t = now()
    order = {
        "order_id": order_id,
        "number": f"BQ-{t.year}-{S.counter:06d}",
        "created_at": t,
        "updated_at": t,
        "status": body.status,
        "lines": body.lines,
    }
    S.orders[order_id] = order
    delivery = send_webhook(order) if WEBHOOK_URL else None
    return {"order": order_view(order), "webhook": delivery}


@app.patch("/_mock/orders/{order_id}/status")
def mock_set_status(order_id: str, status: str):
    order = S.orders[order_id]
    order["status"], order["updated_at"] = status, now()
    return order_view(order)


@app.post("/_mock/reference/{list_name}/{code}/active")
def mock_toggle_code(list_name: str, code: str, is_active: bool):
    values = S.lists[list_name]
    key = next(k for k in values if str(k) == code)
    values[key]["active"] = is_active
    return lists_payload()


def send_webhook(order: dict) -> dict:
    event = {
        "event_id": f"evt-{order['order_id']}",
        "type": "order.created",
        "occurred_at": iso(now()),
        "order": order_view(order),
    }
    raw = json.dumps(event, separators=(",", ":")).encode()
    ts = str(int(time.time()))
    headers = {
        "Content-Type": "application/json",
        "X-Timestamp": ts,
        "X-Key-Id": WEBHOOK_KEY_ID,
        "X-Signature": sign(WEBHOOK_SECRET, ts, raw),
    }
    try:
        r = httpx.post(WEBHOOK_URL, content=raw, headers=headers, timeout=5)
        return {"status_code": r.status_code}
    except httpx.HTTPError as exc:
        return {"error": str(exc)}
