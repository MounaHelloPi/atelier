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
    correctable_cards,
    punch_history,
)
from atelier.models import Card, Punch, PunchKind, Worker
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
        typed: dict[str, str] | None = None,
        done: tuple[str, Punch] | None = None,
        forgotten: date | None = None,
    ) -> Response:
        """Un jour par ligne, le dernier ouvert ; `refused` : pointage dont l'annulation échoue ;
        `typed` : ajout refusé, remis dans ses cases ; `done` : correction qui vient d'être faite,
        avec sa phrase."""
        history = punch_history(session, worker)
        days: list[tuple[date, list[HistoryRow]]] = [
            (day, list(rows))
            for day, rows in groupby(history, key=lambda r: to_local(r.punch.at).date())
        ]
        about = refused or (done[1] if done else None)
        shown = to_local(about.at).date() if about else days[0][0] if days else None
        today = to_local(clock()).date().isoformat()
        to_end, to_start = correctable_cards(session, worker)
        card_ids = {row.punch.card_id for row in history if row.punch.card_id is not None}
        ctx = {
            "worker": worker,
            "name": worker_names(session)[worker.code],
            "days": days,
            "opened": shown,
            "cards": {c.id: c for c in session.query(Card).filter(Card.id.in_(card_ids))},
            "to_end": to_end,
            "to_start": to_start,
            "today": today,
            "typed": typed or {"date": today},
            "done": done,
            "forgotten": forgotten,
            "local_day": lambda at: to_local(at).strftime("%d/%m/%Y"),
            "local_hour": lambda at: to_local(at).strftime("%H:%M"),
            "kinds": ADDABLE,
            "max_reason": MAX_REASON,
            "error": error,
        }
        return render(request, "corrections.html", ctx, 422 if error else 200)

    @app.get("/ouvrieres/{worker_id}/pointages", response_class=HTMLResponse)
    def show_corrections(
        request: Request,
        worker_id: int,
        ajoute: int | None = None,
        annule: int | None = None,
        depart_oublie: date | None = None,
    ) -> Response:
        """`ajoute`, `annule` : pointage qui vient d'être corrigé. `depart_oublie` : jour du départ
        à ajouter ; il ne reste que l'heure à écrire."""
        with factory() as session:
            worker = _worker(session, worker_id)
            punch_id, key = (annule, "cancelled") if annule is not None else (ajoute, "added")
            p = session.get(Punch, punch_id) if punch_id is not None else None
            mine = p is not None and p.worker_id == worker.id
            done = (f"correction.done_{key}", p) if p is not None and mine else None
            typed = None
            if depart_oublie is not None:
                typed = {
                    "kind": PunchKind.DEPARTURE.value,
                    "date": depart_oublie.isoformat(),
                }
            return page(request, session, worker, typed=typed, done=done, forgotten=depart_oublie)

    @app.post("/ouvrieres/{worker_id}/pointages")
    async def post_add(request: Request, worker_id: int) -> Response:
        form = await read_form(request)
        typed = {name: field(form, name) for name in ("kind", "date", "time", "reason")}
        start = typed["kind"] == PunchKind.CARD_START.value
        typed["card"] = field(form, "start_card" if start else "end_card")
        with factory() as session:
            worker = _worker(session, worker_id)
            try:
                kind = PunchKind(field(form, "kind"))
                local = datetime.strptime(
                    f"{field(form, 'date')} {field(form, 'time')}", "%Y-%m-%d %H:%M"
                )
            except ValueError:
                return page(request, session, worker, "correction.error.time", typed=typed)
            try:
                added = add_punch(
                    session,
                    worker.code,
                    kind,
                    at=from_local(local),
                    now=clock(),
                    reason=field(form, "reason"),
                    actor=OWNER,
                    card_id=int(typed["card"]) if typed["card"].isdecimal() else None,
                )
                session.commit()
            except CorrectionError as err:
                session.rollback()
                return page(request, session, worker, err.key, typed=typed)
            url = f"/ouvrieres/{worker_id}/pointages?ajoute={added.id}"
        return RedirectResponse(url, status_code=303)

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
        url = f"/ouvrieres/{worker_id}/pointages?annule={punch_id}"
        return RedirectResponse(url, status_code=303)
