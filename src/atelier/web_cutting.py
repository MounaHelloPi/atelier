"""Écran de la coupe d'un ordre (tâche 1.5) : quantité coupée et lots, par variante."""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.cutting import (
    CuttingRefusedError,
    batch_cards,
    cutting_cards,
    propose_batch_sizes,
    record_cut,
)
from atelier.models import Card, CardKind, CardStatus, ProductionOrder
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER


def _parse_sizes(text: str) -> list[int] | None:
    """« 10 10 4 » ou « 10, 10, 4 » ; vide = proposition par défaut."""
    parts = text.replace(",", " ").split()
    if not parts:
        return None
    try:
        return [int(p) for p in parts]
    except ValueError as exc:
        raise CuttingRefusedError("cut.error.batch_sizes") from exc


def register(app: FastAPI, templates: Jinja2Templates, *, default_batch_size: int) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["card_status_key"] = lambda status: f"card_status.{status.value}"

    def page(
        request: Request,
        session: Session,
        order: ProductionOrder,
        error: tuple[int, str] | None = None,
    ) -> Response:
        rows: list[dict[str, Any]] = []
        for card in cutting_cards(session, order):
            batches = batch_cards(session, order, card.variant_id)
            numbers = sorted({b.batch_number for b in batches if b.batch_number is not None})
            sizes = [next(b.quantity for b in batches if b.batch_number == n) for n in numbers]
            proposal = (
                sizes
                if sizes
                else propose_batch_sizes(
                    card.quantity if card.cut_quantity is None else card.cut_quantity,
                    default_batch_size,
                )
            )
            rows.append(
                {
                    "card": card,
                    "finished": card.status is CardStatus.DONE,
                    "batches": batches,
                    "proposal": " ".join(str(s) for s in proposal),
                    "error": error[1] if error and error[0] == card.id else None,
                }
            )
        ctx = {"order": order, "rows": rows, "default_batch_size": default_batch_size}
        return templates.TemplateResponse(
            request, "cutting.html", ctx, status_code=422 if error else 200
        )

    def _order(session: Session, order_id: int) -> ProductionOrder:
        order = session.get(ProductionOrder, order_id)
        if order is None:
            raise HTTPException(404)
        return order

    @app.get("/ordres/{order_id}/coupe", response_class=HTMLResponse)
    def show_cutting(request: Request, order_id: int) -> Response:
        with factory() as session:
            return page(request, session, _order(session, order_id))

    @app.post("/ordres/{order_id}/coupe/{card_id}")
    async def post_cut(request: Request, order_id: int, card_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            order = _order(session, order_id)
            card = session.get(Card, card_id)
            if card is None or card.order_id != order.id or card.kind is not CardKind.CUTTING:
                raise HTTPException(404)
            try:
                try:
                    cut_quantity = int(field(form, "cut_quantity"))
                except ValueError as exc:
                    raise CuttingRefusedError("cut.error.quantity") from exc
                record_cut(
                    session,
                    card,
                    cut_quantity,
                    batch_sizes=_parse_sizes(field(form, "batch_sizes")),
                    default_batch_size=default_batch_size,
                    actor=OWNER,
                )
                session.commit()
            except CuttingRefusedError as err:
                session.rollback()
                return page(request, session, order, (card.id, err.key))
        return RedirectResponse(f"/ordres/{order_id}/coupe", status_code=303)
