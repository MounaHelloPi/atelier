"""Écrans pour corriger, suspendre ou annuler une commande enregistrée (ADR 0067)."""

from collections.abc import Callable
from datetime import date, datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.config import Settings
from atelier.cutting import MAX_CUT
from atelier.models import CLOSED_ORDERS, PRODUCING, OrderStatus, ProductionOrder
from atelier.order_changes import (
    OrderChangeError,
    accepts_new_pieces,
    cancel_effects,
    cancel_order,
    correct_order,
    resume_order,
    started_cuts,
    suspend_order,
)
from atelier.shop import ShopGateway
from atelier.variants import variant_choices
from atelier.web_day import CHOICE, Form, with_choice
from atelier.web_forms import FormError, field, read_form, rows
from atelier.web_orders import OWNER, check_many, many_pieces, refusals


def _quantities(form: Form) -> dict[str, int]:
    """Une case vide vaut zéro : la taille est retirée."""
    quantities = {}
    for sku, typed in rows(form, "sku", "quantity"):
        try:
            quantities[sku.strip()] = int(typed.strip() or 0)
        except ValueError as exc:
            raise FormError("form.error.number") from exc
    if any(q < 0 for q in quantities.values()):
        raise FormError("form.error.number")
    if any(q > MAX_CUT for q in quantities.values()):
        raise FormError("form.error.too_many", max=MAX_CUT)
    return quantities


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
    shop: ShopGateway,
) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def get_order(session: Session, order_id: int) -> ProductionOrder:
        order = session.get(ProductionOrder, order_id)
        if order is None:
            raise HTTPException(404)
        return order

    def go(url: str) -> Response:
        return RedirectResponse(url, status_code=303)

    def correct_page(
        request: Request,
        session: Session,
        order: ProductionOrder,
        error: FormError | None = None,
        typed: Form | None = None,
    ) -> Response:
        """`typed` : saisie refusée, remise dans ses cases."""
        form = typed or {}
        started = started_cuts(session, order)
        fixed = [line for line in order.lines if line.variant_id in started]
        fixed_skus = {line.variant.sku for line in fixed}
        editable = {
            line.variant.sku: str(line.quantity)
            for line in order.lines
            if line.variant.sku not in fixed_skus
        }
        for sku, quantity in zip(form.get("sku", []), form.get("quantity", []), strict=False):
            if sku in editable:
                editable[sku] = quantity
        choice = {name: field(form, name) for name in CHOICE}
        draft = order.status is OrderStatus.DRAFT
        many = error.params["count"] if error and error.key == "form.error.many" else None
        ctx = {
            "order": order,
            "fixed": fixed,
            "editable": list(editable.items()),
            "can_add": accepts_new_pieces(order),
            "choice": choice,
            "choice_open": any(choice.values()),
            **variant_choices(session, settings.locale),
            "due_date": field(form, "due_date") if typed else order.due_date.isoformat(),
            # Un brouillon corrige sa consigne sur la page de la commande.
            "instructions": None
            if draft
            else field(form, "instructions")
            if typed
            else order.instructions,
            "many": many,
            "error": error,
        }
        return templates.TemplateResponse(
            request, "order_correct.html", ctx, status_code=422 if error else 200
        )

    @app.get("/ordres/{order_id}/corriger", response_class=HTMLResponse)
    def show_correct(request: Request, order_id: int) -> Response:
        with factory() as session:
            order = get_order(session, order_id)
            if order.status in CLOSED_ORDERS:
                return go(f"/ordres/{order_id}")
            return correct_page(request, session, order)

    def correct(session: Session, order: ProductionOrder, form: Form) -> None:
        try:
            due = date.fromisoformat(field(form, "due_date"))
        except ValueError as exc:
            raise FormError("form.error.due_date") from exc
        chosen = with_choice(session, shop, order.article, form, settings.locale)
        if chosen is not form and field(form, "new_quantity") in {"", "0"}:
            raise FormError("form.error.quantity")  # couleur choisie, sans nombre de pièces
        quantities = _quantities(chosen)
        before = {line.variant.sku: line.quantity for line in order.lines}
        total = sum({**before, **quantities}.values())
        if total != sum(before.values()) and many_pieces(total):
            check_many(total, form)
        given = "instructions" in form and order.status is not OrderStatus.DRAFT
        with refusals():
            try:
                correct_order(
                    session,
                    shop,
                    order,
                    due_date=due,
                    instructions=field(form, "instructions") if given else order.instructions,
                    quantities=quantities,
                    at=clock(),
                    min_batches=settings.median_min_batches,
                    actor=OWNER,
                )
            except OrderChangeError as exc:
                raise FormError(exc.key) from exc

    @app.post("/ordres/{order_id}/corriger")
    async def post_correct(request: Request, order_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            order = get_order(session, order_id)
            try:
                correct(session, order, form)
                session.commit()
            except FormError as err:
                session.rollback()
                return correct_page(request, session, order, err, form)
        return go(f"/ordres/{order_id}")

    @app.post("/ordres/{order_id}/suspendre")
    def post_suspend(order_id: int) -> Response:
        """Un second clic, ou une commande finie entre-temps, ne change rien."""
        with factory() as session:
            try:
                suspend_order(session, get_order(session, order_id), at=clock(), actor=OWNER)
                session.commit()
            except OrderChangeError:
                session.rollback()
        return go(f"/ordres/{order_id}")

    @app.post("/ordres/{order_id}/reprendre")
    async def post_resume(request: Request, order_id: int) -> Response:
        """`liste` : le bouton était dans « À faire », on y revient."""
        from_list = field(await read_form(request), "liste")
        with factory() as session:
            try:
                resume_order(session, get_order(session, order_id), actor=OWNER)
                session.commit()
            except OrderChangeError:
                session.rollback()
        if from_list:
            return go(f"/a-faire?ouverte={order_id}#commande-{order_id}")
        return go(f"/ordres/{order_id}")

    def cancel_page(
        request: Request, session: Session, order: ProductionOrder, error: FormError | None = None
    ) -> Response:
        ctx = {
            "order": order,
            "effects": cancel_effects(session, order),
            "can_ship": order.status in PRODUCING,
            "error": error,
        }
        return templates.TemplateResponse(
            request, "order_cancel.html", ctx, status_code=422 if error else 200
        )

    @app.get("/ordres/{order_id}/annuler", response_class=HTMLResponse)
    def show_cancel(request: Request, order_id: int) -> Response:
        with factory() as session:
            order = get_order(session, order_id)
            if order.status in CLOSED_ORDERS:
                return go(f"/ordres/{order_id}")
            return cancel_page(request, session, order)

    @app.post("/ordres/{order_id}/annuler")
    def post_cancel(request: Request, order_id: int) -> Response:
        with factory() as session:
            order = get_order(session, order_id)
            if order.status in CLOSED_ORDERS:
                return go(f"/ordres/{order_id}")
            try:
                cancel_order(
                    session,
                    order,
                    at=clock(),
                    min_batches=settings.median_min_batches,
                    actor=OWNER,
                )
                session.commit()
            except OrderChangeError as err:
                session.rollback()
                return cancel_page(request, session, order, FormError(err.key))
        return go(f"/ordres/{order_id}")
