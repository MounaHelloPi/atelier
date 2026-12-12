"""Écran des blocages (tâche 4.3, ADR 0026) : vue d'ensemble, déclaration et levée."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, close_blockage, open_blockage
from atelier.models import Blockage, BlockageCause, Card, CardStatus, Operation
from atelier.stoppages import build_stoppages
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER


def parse_target(value: str) -> dict[str, int]:
    """« operation:3 » ou « card:12 » : une seule liste à l'écran pour les deux cibles."""
    kind, _, raw = value.partition(":")
    if kind not in {"operation", "card"} or not raw.isdecimal():
        raise BlockageError("blockage.error.target")
    return {f"{kind}_id": int(raw)}


def parse_cause(value: str) -> BlockageCause:
    try:
        return BlockageCause(value)
    except ValueError as exc:
        raise BlockageError("blockage.error.cause") from exc


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["cause_key"] = lambda c: f"blockage.cause.{c}"
    templates.env.globals["hint_key"] = lambda c: f"blockage.hint.{c}"

    def page(request: Request, session: Session, error: str | None = None) -> Response:
        open_cards = session.query(Card).filter(Card.status != CardStatus.DONE)
        ctx = {
            "stopped": build_stoppages(session, clock()),
            "operations": session.query(Operation).order_by(Operation.code).all(),
            "cards": open_cards.order_by(Card.id).all(),
            "causes": [c.value for c in BlockageCause],
            "error": error,
        }
        return templates.TemplateResponse(
            request, "blockages.html", ctx, status_code=422 if error else 200
        )

    @app.get("/blocages", response_class=HTMLResponse)
    def show_blockages(request: Request) -> Response:
        with factory() as session:
            return page(request, session)

    @app.post("/blocages")
    async def post_blockage(request: Request) -> Response:
        form = await read_form(request)
        with factory() as session:
            try:
                target = parse_target(field(form, "target"))
                cause = parse_cause(field(form, "cause"))
                open_blockage(session, cause, at=clock(), actor=OWNER, **target)
                session.commit()
            except BlockageError as err:
                session.rollback()
                return page(request, session, err.key)
        return RedirectResponse("/blocages", status_code=303)

    @app.post("/blocages/{blockage_id}/lever")
    def post_close(blockage_id: int) -> Response:
        with factory() as session:
            blockage = session.get(Blockage, blockage_id)
            if blockage is None:
                raise HTTPException(404)
            close_blockage(session, blockage, at=clock(), actor=OWNER)
            session.commit()
        return RedirectResponse("/blocages", status_code=303)
