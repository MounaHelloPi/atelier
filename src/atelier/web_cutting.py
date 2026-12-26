"""Écran de la coupe d'un ordre (tâche 1.5) : quantité coupée et lots, par variante."""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.cutting import (
    MAX_CUT,
    CuttingRefusedError,
    batch_cards,
    cutting_cards,
    propose_batch_sizes,
    record_cut,
)
from atelier.i18n import translate
from atelier.models import CLOSED_ORDERS, Card, CardKind, CardStatus, ProductionOrder
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER

OTHER_SIZES = "autre"
SIZES = (5, 10, 15, 20)  # tailles de lot proposées, avec celle du réglage


class LotsTotalError(CuttingRefusedError):
    """Le total des lots n'est pas la quantité coupée : le message dit de combien."""

    def __init__(self, total: int, quantity: int) -> None:
        super().__init__("cut.error.lots_short" if total < quantity else "cut.error.lots_over")
        self.params = {"total": total, "quantity": quantity, "gap": abs(quantity - total)}


def _parse_sizes(text: str) -> list[int] | None:
    """« 10 10 4 » ou « 10, 10, 4 » ; vide = proposition par défaut."""
    parts = text.replace(",", " ").split()
    if not parts:
        return None
    try:
        return [int(p) for p in parts]
    except ValueError as exc:
        raise CuttingRefusedError("cut.error.batch_sizes") from exc


def _sizes(form: dict[str, list[str]], cut_quantity: int) -> list[int] | None:
    """Taille choisie d'un clic, ou « Autres tailles » écrites à la main."""
    per_lot = field(form, "batch_size")
    if per_lot in {"", OTHER_SIZES}:
        sizes = _parse_sizes(field(form, "batch_sizes"))
        if sizes and min(sizes) > 0 and sum(sizes) != cut_quantity:
            raise LotsTotalError(sum(sizes), cut_quantity)
        return sizes
    try:
        return propose_batch_sizes(cut_quantity, int(per_lot))
    except ValueError as exc:
        raise CuttingRefusedError("cut.error.batch_sizes") from exc


def _cut_quantity(form: dict[str, list[str]]) -> int:
    try:
        quantity = int(field(form, "cut_quantity"))
    except ValueError as exc:
        raise CuttingRefusedError("cut.error.quantity") from exc
    if not 0 < quantity <= MAX_CUT:
        raise CuttingRefusedError("cut.error.quantity")
    return quantity


def register(
    app: FastAPI, templates: Jinja2Templates, *, default_batch_size: int, locale: str = "fr"
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["card_status_key"] = lambda status: f"card_status.{status.value}"

    def refusal_text(err: CuttingRefusedError) -> str:
        params = err.params if isinstance(err, LotsTotalError) else {}
        return translate(locale, err.key, **params)

    def page(
        request: Request,
        session: Session,
        order: ProductionOrder,
        error: tuple[int, CuttingRefusedError] | None = None,
        form: dict[str, list[str]] | None = None,
        created: int | None = None,
    ) -> Response:
        rows: list[dict[str, Any]] = []
        for card in cutting_cards(session, order):
            batches = batch_cards(session, order, card.variant_id)
            numbers = sorted({b.batch_number for b in batches if b.batch_number is not None})
            sizes = [next(b.quantity for b in batches if b.batch_number == n) for n in numbers]
            quantity = card.quantity if card.cut_quantity is None else card.cut_quantity
            choice: int | str = default_batch_size
            if sizes:
                same = sizes == propose_batch_sizes(quantity, sizes[0])
                choice = sizes[0] if same else OTHER_SIZES
            offered = {*SIZES, default_batch_size}
            if isinstance(choice, int):
                offered.add(choice)
            typed = form if error is not None and error[0] == card.id else None
            rows.append(
                {
                    "card": card,
                    "finished": card.status is CardStatus.DONE,
                    "lots": sizes,
                    "locked": order.status in CLOSED_ORDERS
                    or any(b.status is not CardStatus.TODO for b in batches),
                    "quantity": field(typed, "cut_quantity") if typed else quantity,
                    "choice": field(typed, "batch_size") if typed else str(choice),
                    "offered": [str(size) for size in sorted(offered)],
                    "other": field(typed, "batch_sizes") if typed else " ".join(map(str, sizes)),
                    "preview": sizes or propose_batch_sizes(quantity, default_batch_size),
                    "error": refusal_text(error[1]) if error and error[0] == card.id else None,
                }
            )
        ctx = {"order": order, "rows": rows, "created": created}
        return templates.TemplateResponse(
            request, "cutting.html", ctx, status_code=422 if error else 200
        )

    def _order(session: Session, order_id: int) -> ProductionOrder:
        order = session.get(ProductionOrder, order_id)
        if order is None:
            raise HTTPException(404)
        return order

    def _cut(session: Session, order: ProductionOrder, card_id: int) -> Card:
        card = session.get(Card, card_id)
        if card is None or card.order_id != order.id or card.kind is not CardKind.CUTTING:
            raise HTTPException(404)
        return card

    @app.get("/ordres/{order_id}/coupe", response_class=HTMLResponse)
    def show_cutting(request: Request, order_id: int, prets: int | None = None) -> Response:
        """`prets` : carte de coupe dont les lots viennent d'être créés."""
        with factory() as session:
            return page(request, session, _order(session, order_id), created=prets)

    @app.get("/ordres/{order_id}/coupe/{card_id}/apercu", response_class=HTMLResponse)
    def preview(request: Request, order_id: int, card_id: int) -> Response:
        """Les lots que donnerait la saisie en cours ; rien n'est enregistré."""
        names = ("cut_quantity", "batch_size", "batch_sizes")
        form = {name: request.query_params.getlist(name) for name in names}
        ctx: dict[str, Any] = {}
        with factory() as session:
            order = _order(session, order_id)
            card = _cut(session, order, card_id)
            try:
                quantity = _cut_quantity(form)
                sizes = _sizes(form, quantity)
                if sizes is None:
                    sizes = propose_batch_sizes(quantity, default_batch_size)
                if any(size < 1 for size in sizes) or sum(sizes) != quantity:
                    raise CuttingRefusedError("cut.error.batch_sizes")
                ctx = {"lots": sizes, "gap": quantity - card.quantity}
            except CuttingRefusedError as err:
                ctx = {"refused": refusal_text(err)}
            ctx["article"] = order.article.name
            return templates.TemplateResponse(request, "_lots_preview.html", ctx)

    @app.post("/ordres/{order_id}/coupe/{card_id}")
    async def post_cut(request: Request, order_id: int, card_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            order = _order(session, order_id)
            card = _cut(session, order, card_id)
            try:
                cut_quantity = _cut_quantity(form)
                record_cut(
                    session,
                    card,
                    cut_quantity,
                    batch_sizes=_sizes(form, cut_quantity),
                    default_batch_size=default_batch_size,
                    actor=OWNER,
                )
                session.commit()
            except CuttingRefusedError as err:
                session.rollback()
                return page(request, session, order, (card.id, err), form)
        return RedirectResponse(f"/ordres/{order_id}/coupe?prets={card_id}", status_code=303)
