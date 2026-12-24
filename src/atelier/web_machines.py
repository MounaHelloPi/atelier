"""Écran des machines (tâche 8.8, ADR 0043) : en marche ou en panne, rangées par opération."""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.blockages import close_blockage, open_blockages
from atelier.machines import (
    MAX_NAME,
    MachineError,
    add_machine,
    machines,
    remove_machine,
    set_down,
    set_running,
    stopped_operations,
)
from atelier.models import Machine, Operation
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER
from atelier.works import operation_of, work_choices

MACHINES = "/machines"
CUTTING = "coupe"


def parse_operation(session: Session, value: str, locale: str) -> int | None:
    """« coupe » ou un travail de la liste ; vide ou illisible : refusé."""
    if value == CUTTING:
        return None
    try:
        return operation_of(session, value, locale, actor=OWNER)
    except ValueError as exc:
        raise MachineError("machine.error.operation") from exc


def register(
    app: FastAPI, templates: Jinja2Templates, clock: Callable[[], datetime], locale: str
) -> None:
    factory: Callable[[], Session] = app.state.session_factory

    def page(
        request: Request,
        session: Session,
        error: str | None = None,
        typed: dict[str, str] | None = None,
    ) -> Response:
        """`typed` : saisie refusée, remise dans le formulaire."""
        known, stopped = machines(session), stopped_operations(session)
        operations = session.query(Operation).order_by(Operation.id).all()
        places = [(None, None), *((op.id, op.name) for op in operations)]
        # Travail arrêté en entier, dit à l'assistant : il se lève aussi d'ici.
        held = {b.operation_id: b for b in open_blockages(session) if b.operation_id is not None}
        ctx = {
            "groups": [
                (
                    name,
                    op_id in stopped,
                    [m for m in known if m.operation_id == op_id],
                    held.get(op_id),
                )
                for op_id, name in places
                if op_id in held or any(m.operation_id == op_id for m in known)
            ],
            "work_choices": work_choices(session, locale),
            "cutting": CUTTING,
            "max_name": MAX_NAME,
            "error": error,
            "typed": typed or {},
        }
        status = 422 if error else 200
        return templates.TemplateResponse(request, "machines.html", ctx, status_code=status)

    @app.get(MACHINES, response_class=HTMLResponse)
    def show_machines(request: Request) -> Response:
        with factory() as session:
            return page(request, session)

    @app.post(MACHINES)
    async def post_machine(request: Request) -> Response:
        form = await read_form(request)
        typed = {"name": field(form, "name"), "operation": field(form, "operation")}
        with factory() as session:
            try:
                operation_id = parse_operation(session, typed["operation"], locale)
                add_machine(session, typed["name"], operation_id, actor=OWNER)
                session.commit()
            except MachineError as err:
                session.rollback()
                return page(request, session, err.key, typed)
        return RedirectResponse(MACHINES, status_code=303)

    def change(machine_id: int, action: Callable[[Session, Machine], None]) -> Response:
        with factory() as session:
            machine = session.get(Machine, machine_id)
            if machine is None or not machine.active:
                raise HTTPException(404)
            action(session, machine)
            session.commit()
        return RedirectResponse(MACHINES, status_code=303)

    @app.post("/machines/travaux/{operation_id}/reprise")
    def post_release(operation_id: int) -> Response:
        with factory() as session:
            found = [b for b in open_blockages(session) if b.operation_id == operation_id]
            if not found:
                raise HTTPException(404)
            for blockage in found:
                close_blockage(session, blockage, at=clock(), actor=OWNER)
            session.commit()
        return RedirectResponse(MACHINES, status_code=303)

    @app.post("/machines/{machine_id}/panne")
    def post_down(machine_id: int) -> Response:
        return change(machine_id, lambda s, m: set_down(s, m, at=clock(), actor=OWNER))

    @app.post("/machines/{machine_id}/marche")
    def post_running(machine_id: int) -> Response:
        return change(machine_id, lambda s, m: set_running(s, m, actor=OWNER))

    @app.post("/machines/{machine_id}/retirer")
    def post_remove(machine_id: int) -> Response:
        return change(machine_id, lambda s, m: remove_machine(s, m, actor=OWNER))
