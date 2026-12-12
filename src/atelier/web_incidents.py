"""Écrans des imprévus (tâche 2.3, ADR 0022) : saisie, lecture par l'agent, réponse, plan.

Chaque appel au modèle se fait hors transaction (préparation, appel, puis trace) et hors
de la boucle asynchrone : les pointages restent libres.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.config import Settings
from atelier.day import URLS
from atelier.models import Incident, IncidentStatus
from atelier.planning.agent import AgentClient, AgentResult
from atelier.planning.incidents import (
    MAX_TEXT,
    IncidentError,
    ReadingInput,
    ask_reading,
    mark_day_incomplete,
    prepare_incident_plan,
    prepare_reading,
    record_incident_plan,
    record_reading,
    report_incident,
)
from atelier.planning.service import ask_agent
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER

KNOWN_ERRORS = {"incident.error.empty", "incident.error.name", "incident.error.too_long"}


def read_with_agent(
    factory: Callable[[], Session],
    settings: Settings,
    agent_client: Callable[[], AgentClient],
    reading: ReadingInput,
) -> None:
    """Lecture par l'agent : appel hors transaction, puis trace."""
    model, max_steps = settings.agent_model, settings.agent_max_steps
    try:
        client = agent_client()
    except Exception:  # client impossible à créer : l'imprévu reste à lire
        return
    loop = ask_reading(client, reading, model=model, max_steps=max_steps)
    with factory() as session:
        record_reading(session, reading, loop, model=model, max_steps=max_steps)
        session.commit()


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
    agent_client: Callable[[], AgentClient],
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["incident_status_key"] = lambda s: f"incident.status.{s.value}"
    model, max_steps = settings.agent_model, settings.agent_max_steps
    min_batches = settings.median_min_batches

    def render(request: Request, name: str, ctx: dict[str, Any], status: int = 200) -> Response:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def list_page(
        request: Request, session: Session, *, error: str | None = None, text: str = ""
    ) -> Response:
        incidents = session.query(Incident).order_by(Incident.id.desc()).all()
        ctx = {"incidents": incidents, "error": error, "text": text, "max_text": MAX_TEXT}
        return render(request, "incidents.html", ctx, 422 if error else 200)

    def _incident(session: Session, incident_id: int) -> Incident:
        incident = session.get(Incident, incident_id)
        if incident is None:
            raise HTTPException(404)
        return incident

    @app.get("/imprevus", response_class=HTMLResponse)
    def show_incidents(request: Request) -> Response:
        with factory() as session:
            return list_page(request, session)

    @app.post("/imprevus")
    async def post_incident(request: Request) -> Response:
        form = await read_form(request)
        text = field(form, "text")
        with factory() as session:
            try:
                incident = report_incident(
                    session,
                    text,
                    at=clock(),
                    day_incomplete=field(form, "day_incomplete") == "on",
                    actor=OWNER,
                )
                reading = prepare_reading(session, incident, at=clock(), min_batches=min_batches)
                session.commit()
            except IncidentError as err:
                session.rollback()
                return list_page(request, session, error=err.key, text=text)
        await run_in_threadpool(read_with_agent, factory, settings, agent_client, reading)
        return RedirectResponse(f"/imprevus/{reading.incident_id}", status_code=303)

    @app.get("/imprevus/{incident_id}", response_class=HTMLResponse)
    def show_incident(request: Request, incident_id: int, erreur: str | None = None) -> Response:
        with factory() as session:
            incident = _incident(session, incident_id)
            error = erreur if erreur in KNOWN_ERRORS else None
            ctx = {"incident": incident, "error": error, "statuses": IncidentStatus}
            return render(request, "incident.html", ctx, 422 if error else 200)

    @app.post("/imprevus/{incident_id}/lecture")
    def post_read_again(incident_id: int, journee: bool = False) -> Response:
        back = URLS["issues"] if journee else f"/imprevus/{incident_id}"
        with factory() as session:
            incident = _incident(session, incident_id)
            try:
                reading = prepare_reading(session, incident, at=clock(), min_batches=min_batches)
            except IncidentError:
                return RedirectResponse(back, status_code=303)
            session.commit()
        read_with_agent(factory, settings, agent_client, reading)
        return RedirectResponse(back, status_code=303)

    @app.post("/imprevus/{incident_id}/journee")
    def post_day_incomplete(incident_id: int) -> Response:
        with factory() as session:
            mark_day_incomplete(session, _incident(session, incident_id), actor=OWNER)
            session.commit()
        return RedirectResponse(f"/imprevus/{incident_id}", status_code=303)

    @app.post("/imprevus/{incident_id}/plan")
    async def post_answer(request: Request, incident_id: int, journee: bool = False) -> Response:
        back = URLS["issues"] if journee else f"/imprevus/{incident_id}"
        plan_url = URLS["plan"] if journee else "/plan"
        form = await read_form(request)
        with factory() as session:
            incident = _incident(session, incident_id)
            try:
                plan_request = prepare_incident_plan(
                    session,
                    incident,
                    field(form, "answer"),
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                )
                session.commit()
            except IncidentError as err:
                session.rollback()
                # La réponse refusée n'est pas gardée : un prénom ne doit pas rester en base.
                return RedirectResponse(f"{back}?erreur={err.key}", status_code=303)
        try:
            client = agent_client()
        except Exception:
            result = AgentResult(proposal=None, error="unavailable", steps=0)
        else:
            result = await run_in_threadpool(
                ask_agent,
                client,
                plan_request.planning,
                model=model,
                max_steps=max_steps,
                context=plan_request.context,
            )
        with factory() as session:
            try:
                decision = record_incident_plan(
                    session, plan_request, result, model=model, max_steps=max_steps, actor=OWNER
                )
                session.commit()
            except IntegrityError:
                session.rollback()
                return RedirectResponse(f"{plan_url}?erreur=concurrent", status_code=303)
        if decision.error:
            return RedirectResponse(f"{plan_url}?erreur={decision.error}", status_code=303)
        if decision.plan is None:
            return RedirectResponse(f"{plan_url}?refus={decision.event_id}", status_code=303)
        return RedirectResponse(plan_url, status_code=303)
