"""Écrans de saisie de la propriétaire : opérations, fiches techniques, ordres (tâche 1.3).

Les formulaires sont lus avec la bibliothèque standard (`application/x-www-form-urlencoded`),
sans dépendance nouvelle. Les messages viennent du catalogue.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.models import Article, Operation, OrderStatus, ProductionOrder
from atelier.orders import (
    FrozenOrderError,
    StepInput,
    UnknownSkuError,
    create_article,
    create_operation,
    create_order,
    get_tech_sheet,
    launch_order,
    save_tech_sheet,
    update_order_steps,
)
from atelier.shop import ShopGateway, ShopUnavailableError

OWNER = "owner"
EMPTY_ROWS = 5


class FormError(ValueError):
    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


async def _form(request: Request) -> dict[str, list[str]]:
    """Formulaire illisible (encodage, format) : traité comme vide, donc refusé avec un message."""
    try:
        return parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    except UnicodeDecodeError:
        return {}


def _rows(form: dict[str, list[str]], *names: str) -> list[tuple[str, ...]]:
    columns = [form.get(name, []) for name in names]
    if len({len(c) for c in columns}) > 1:
        raise FormError("form.error.rows")
    return list(zip(*columns, strict=True))


def _one(form: dict[str, list[str]], name: str) -> str:
    return (form.get(name) or [""])[0].strip()


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise FormError("form.error.number") from exc


def _steps(form: dict[str, list[str]]) -> list[StepInput]:
    steps = []
    for op, secs in _rows(form, "operation_id", "seconds"):
        if not op.strip() and not secs.strip():
            continue
        try:
            steps.append(StepInput(operation_id=_int(op), estimated_seconds_per_piece=_int(secs)))
        except ValidationError as exc:
            raise FormError("form.error.estimate") from exc
    return steps


def _quantities(form: dict[str, list[str]]) -> dict[str, int]:
    quantities: dict[str, int] = {}
    for sku, qty in _rows(form, "sku", "quantity"):
        sku = sku.strip()
        if not sku and not qty.strip():
            continue
        if not sku or sku in quantities:
            raise FormError("form.error.sku_line")
        quantities[sku] = _int(qty)
    if not quantities or any(q <= 0 for q in quantities.values()):
        raise FormError("form.error.quantity")
    return quantities


def register(app: FastAPI, templates: Jinja2Templates, shop: ShopGateway) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["order_status_key"] = lambda s: f"order_status.{s.value}"

    @contextmanager
    def db() -> Iterator[Session]:
        with factory() as session:
            yield session

    def render(request: Request, name: str, ctx: dict[str, Any], status: int = 200) -> Response:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def see_other(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    def _get[T](session: Session, cls: type[T], pk: int) -> T:
        obj = session.get(cls, pk)
        if obj is None:
            raise HTTPException(404)
        return obj

    # Opérations ----------------------------------------------------------
    def operations_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
    ) -> Response:
        ops = session.query(Operation).order_by(Operation.code).all()
        return render(
            request, "operations.html", {"operations": ops, "error": error}, 422 if error else 200
        )

    @app.get("/operations", response_class=HTMLResponse)
    def list_operations(request: Request) -> Response:
        with db() as session:
            return operations_page(request, session)

    @app.post("/operations")
    async def add_operation(request: Request) -> Response:
        form = await _form(request)
        with db() as session:
            try:
                create_operation(session, _one(form, "code"), _one(form, "name"), actor=OWNER)
                session.commit()
            except (ValueError, IntegrityError):
                session.rollback()
                return operations_page(request, session, FormError("form.error.operation"))
        return see_other("/operations")

    # Articles et fiches --------------------------------------------------
    def articles_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
    ) -> Response:
        articles = session.query(Article).order_by(Article.name).all()
        return render(
            request, "articles.html", {"articles": articles, "error": error}, 422 if error else 200
        )

    @app.get("/articles", response_class=HTMLResponse)
    def list_articles(request: Request) -> Response:
        with db() as session:
            return articles_page(request, session)

    @app.post("/articles")
    async def add_article(request: Request) -> Response:
        form = await _form(request)
        with db() as session:
            try:
                article = create_article(session, _one(form, "name"), actor=OWNER)
            except ValueError:
                session.rollback()
                return articles_page(request, session, FormError("form.error.article_name"))
            session.commit()
            return see_other(f"/articles/{article.id}/fiche")

    def sheet_page(
        request: Request, session: Session, article: Article, error: FormError | None = None
    ) -> Response:
        sheet = get_tech_sheet(session, article)
        ctx = {
            "article": article,
            "instructions": sheet.instructions if sheet else "",
            "steps": list(sheet.steps) if sheet else [],
            "operations": session.query(Operation).order_by(Operation.code).all(),
            "empty_rows": EMPTY_ROWS,
            "error": error,
        }
        return render(request, "tech_sheet.html", ctx, 422 if error else 200)

    @app.get("/articles/{article_id}/fiche", response_class=HTMLResponse)
    def show_sheet(request: Request, article_id: int) -> Response:
        with db() as session:
            return sheet_page(request, session, _get(session, Article, article_id))

    @app.post("/articles/{article_id}/fiche")
    async def post_sheet(request: Request, article_id: int) -> Response:
        form = await _form(request)
        with db() as session:
            article = _get(session, Article, article_id)
            try:
                save_tech_sheet(
                    session,
                    article,
                    instructions=_one(form, "instructions"),
                    steps=_steps(form),
                    actor=OWNER,
                )
            except FormError as err:
                session.rollback()
                return sheet_page(request, session, article, err)
            except ValueError:
                session.rollback()
                return sheet_page(request, session, article, FormError("form.error.steps"))
            session.commit()
        return see_other(f"/articles/{article_id}/fiche")

    # Ordres --------------------------------------------------------------
    def orders_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
        values: dict[str, list[str]] | None = None,
    ) -> Response:
        ctx = {
            "orders": session.query(ProductionOrder).order_by(ProductionOrder.id.desc()).all(),
            "articles": session.query(Article).order_by(Article.name).all(),
            "empty_rows": EMPTY_ROWS,
            "error": error,
            "values": values or {},
        }
        return render(request, "orders.html", ctx, 422 if error else 200)

    @app.get("/ordres", response_class=HTMLResponse)
    def list_orders(request: Request) -> Response:
        with db() as session:
            return orders_page(request, session)

    @app.post("/ordres")
    async def add_order(request: Request) -> Response:
        form = await _form(request)
        with db() as session:
            try:
                article = session.get(Article, _int(_one(form, "article_id")))
                if article is None:
                    raise FormError("form.error.article")
                try:
                    due = date.fromisoformat(_one(form, "due_date"))
                except ValueError as exc:
                    raise FormError("form.error.due_date") from exc
                order = create_order(
                    session,
                    shop,
                    article,
                    _quantities(form),
                    due,
                    urgent=_one(form, "urgent") == "on",
                    actor=OWNER,
                )
            except FormError as err:
                session.rollback()
                return orders_page(request, session, err, form)
            except UnknownSkuError as err:
                session.rollback()
                return orders_page(
                    request,
                    session,
                    FormError("form.error.unknown_sku", skus=", ".join(err.skus)),
                    form,
                )
            except ShopUnavailableError:
                session.rollback()
                return orders_page(request, session, FormError("form.error.shop_unavailable"), form)
            except ValueError:
                session.rollback()
                return orders_page(request, session, FormError("form.error.sku_article"), form)
            session.commit()
            return see_other(f"/ordres/{order.id}")

    def order_page(
        request: Request, session: Session, order: ProductionOrder, error: FormError | None = None
    ) -> Response:
        ctx = {
            "order": order,
            "editable": order.status is OrderStatus.DRAFT,
            "operations": session.query(Operation).order_by(Operation.code).all(),
            "empty_rows": EMPTY_ROWS,
            "error": error,
        }
        return render(request, "order.html", ctx, 422 if error else 200)

    @app.get("/ordres/{order_id}", response_class=HTMLResponse)
    def show_order(request: Request, order_id: int) -> Response:
        with db() as session:
            return order_page(request, session, _get(session, ProductionOrder, order_id))

    @app.post("/ordres/{order_id}/etapes")
    async def post_order_steps(request: Request, order_id: int) -> Response:
        form = await _form(request)
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                update_order_steps(
                    session,
                    order,
                    _steps(form),
                    instructions=_one(form, "instructions"),
                    actor=OWNER,
                )
            except FormError as err:
                session.rollback()
                return order_page(request, session, order, err)
            except FrozenOrderError:
                session.rollback()
                return order_page(request, session, order, FormError("form.error.frozen"))
            except ValueError:
                session.rollback()
                return order_page(request, session, order, FormError("form.error.steps"))
            session.commit()
        return see_other(f"/ordres/{order_id}")

    @app.post("/ordres/{order_id}/lancer")
    def post_launch(request: Request, order_id: int) -> Response:
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                launch_order(session, order, actor=OWNER)
            except ValueError:
                session.rollback()
                return order_page(request, session, order, FormError("form.error.launch"))
            session.commit()
        return see_other(f"/ordres/{order_id}")
