"""Écran « À faire » (tâches 4.6 et 8.9) : ce qui attend, et les commandes mises en attente. Le
nombre de décisions est affiché dans le menu."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError
from atelier.holds import HOLD_CAUSES, build_holds, hold_lots, release_order
from atelier.home import build_decisions
from atelier.todo import build_todo
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def waiting() -> dict[str, int]:
        with factory() as session:
            kinds = [d.kind for d in build_decisions(session)]
        return {"all": len(kinds), "shipments": sum(k in {"ship", "resend"} for k in kinds)}

    templates.env.globals["waiting_decisions"] = waiting
    templates.env.globals["lot_name_key"] = lambda lot: f"lot.{lot.kind.value}"
    templates.env.globals["lot_state_key"] = lambda lot: f"lot.state.{lot.state.value}"

    templates.env.globals["cause_key"] = lambda c: f"blockage.cause.{c}"
    templates.env.globals["hold_key"] = lambda c: f"hold.cause.{c}"

    def page(
        request: Request,
        session: Session,
        *,
        launched: int | None = None,
        opened: int | None = None,
        error: str | None = None,
    ) -> Response:
        """`launched` : commande qui vient d'être lancée ; `opened` : commande dépliée."""
        todo = build_todo(session, clock())
        ctx = {
            "todo": todo,
            "launched": launched if any(o.id == launched for o in todo.orders) else None,
            "opened": opened,
            "holds": build_holds(session, todo.orders),
            "hold_causes": [c.value for c in HOLD_CAUSES],
            "error": error,
        }
        return templates.TemplateResponse(
            request, "todo.html", ctx, status_code=422 if error else 200
        )

    @app.get("/a-faire", response_class=HTMLResponse)
    def show_todo(
        request: Request, commande: int | None = None, ouverte: int | None = None
    ) -> Response:
        with factory() as session:
            return page(request, session, launched=commande, opened=ouverte)

    def back_to(order_id: int) -> Response:
        return RedirectResponse(f"/a-faire?ouverte={order_id}#commande-{order_id}", status_code=303)

    @app.post("/ordres/{order_id}/attente")
    async def post_hold(request: Request, order_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            try:
                hold_lots(
                    session,
                    order_id,
                    form.get("lot", []),
                    field(form, "cause"),
                    at=clock(),
                    actor=OWNER,
                )
                session.commit()
            except BlockageError as err:
                session.rollback()
                return page(request, session, opened=order_id, error=err.key)
        return back_to(order_id)

    @app.post("/ordres/{order_id}/reprise")
    async def post_release(request: Request, order_id: int) -> Response:
        cause = field(await read_form(request), "cause")
        with factory() as session:
            if not release_order(session, order_id, cause, at=clock(), actor=OWNER):
                raise HTTPException(404)
            session.commit()
        return back_to(order_id)
