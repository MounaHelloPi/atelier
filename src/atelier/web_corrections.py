"""Écran de correction des pointages (tâche 2.4, ADR 0023) : historique d'une ouvrière,
ajout d'un pointage oublié, annulation d'un pointage erroné, motif obligatoire.

Les heures sont saisies et affichées dans le fuseau de l'atelier, stockées en UTC (ADR 0020).
"""

from collections.abc import Callable
from datetime import date, datetime
from itertools import groupby
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.clock import from_local, to_local
from atelier.corrections import (
    ADDABLE,
    MAX_REASON,
    CorrectionError,
    HistoryRow,
    add_punch,
    cancel_punch,
    punch_history,
)
from atelier.models import Punch, PunchKind, Worker
from atelier.names import worker_names
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER


def register(app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime]) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def render(request: Request, name: str, ctx: dict[str, Any], status: int = 200) -> Response:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def _worker(session: Session, worker_id: int) -> Worker:
        worker = session.get(Worker, worker_id)
        if worker is None or not worker.active:  # retirée : ses pointages ne changent plus
            raise HTTPException(404)
        return worker

    def page(
        request: Request,
        session: Session,
        worker: Worker,
        error: str | None = None,
        refused: Punch | None = None,
    ) -> Response:
        """Un jour par ligne, le dernier ouvert ; `refused` : pointage dont l'annulation échoue."""
        history = punch_history(session, worker)
        days: list[tuple[date, list[HistoryRow]]] = [
            (day, list(rows))
            for day, rows in groupby(history, key=lambda r: to_local(r.punch.at).date())
        ]
        shown = to_local(refused.at).date() if refused else days[0][0] if days else None
        ctx = {
            "worker": worker,
            "name": worker_names(session)[worker.code],
            "days": days,
            "opened": shown,
            "local_hour": lambda at: to_local(at).strftime("%H:%M"),
            "kinds": ADDABLE,
            "max_reason": MAX_REASON,
            "error": error,
        }
        return render(request, "corrections.html", ctx, 422 if error else 200)

    @app.get("/ouvrieres/{worker_id}/pointages", response_class=HTMLResponse)
    def show_corrections(request: Request, worker_id: int) -> Response:
        with factory() as session:
            return page(request, session, _worker(session, worker_id))

    @app.post("/ouvrieres/{worker_id}/pointages")
    async def post_add(request: Request, worker_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            worker = _worker(session, worker_id)
            try:
                kind = PunchKind(field(form, "kind"))
                local = datetime.strptime(
                    f"{field(form, 'date')} {field(form, 'time')}", "%Y-%m-%d %H:%M"
                )
            except ValueError:
                return page(request, session, worker, "correction.error.time")
            card_text = field(form, "card")
            try:
                add_punch(
                    session,
                    worker.code,
                    kind,
                    at=from_local(local),
                    now=clock(),
                    reason=field(form, "reason"),
                    actor=OWNER,
                    card_id=int(card_text) if card_text.isdigit() else None,
                )
                session.commit()
            except CorrectionError as err:
                session.rollback()
                return page(request, session, worker, err.key)
        return RedirectResponse(f"/ouvrieres/{worker_id}/pointages", status_code=303)

    @app.post("/ouvrieres/{worker_id}/pointages/{punch_id}/annuler")
    async def post_cancel(request: Request, worker_id: int, punch_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            worker = _worker(session, worker_id)
            p = session.get(Punch, punch_id)
            if p is None or p.worker_id != worker.id:
                raise HTTPException(404)
            try:
                cancel_punch(session, punch_id, reason=field(form, "reason"), actor=OWNER)
                session.commit()
            except CorrectionError as err:
                session.rollback()
                return page(request, session, worker, err.key, p)
        return RedirectResponse(f"/ouvrieres/{worker_id}/pointages", status_code=303)
