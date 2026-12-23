"""Écran des soucis (tâche 8.9, ADR 0026 et 0043) : une question par écran.

Le même écran sert au menu (`/blocages`) et à « Préparer ma journée » (`/journee/soucis`), qui
montre ses étapes et les imprévus à finir. D'abord « Qu'est-ce qui bloque ? », puis ce qui
attend ; un clic déclare, un clic lève.
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, close_blockage, open_blockage, open_blockages
from atelier.config import Settings
from atelier.day import URLS, record_no_issue
from atelier.lots import OrderWork, orders_with_lots
from atelier.machines import machines, set_down, set_running
from atelier.models import Blockage, BlockageCause, Incident, IncidentStatus, Machine, Operation
from atelier.planning.agent import AgentClient
from atelier.planning.incidents import MAX_TEXT, IncidentError, prepare_reading, report_incident
from atelier.stoppages import build_troubles
from atelier.web_forms import field, read_form
from atelier.web_incidents import KNOWN_ERRORS, read_with_agent
from atelier.web_orders import OWNER

ISSUES = "/blocages"
GUIDED = URLS["issues"]
CAUSES = {c.value for c in BlockageCause}
TARGETS = {"operation", "card", "order", "machine"}


def parse_target(value: str) -> tuple[str, int]:
    """« operation:3 », « card:12 », « order:7 » (tous ses lots) ou « machine:2 »."""
    kind, _, raw = value.partition(":")
    if kind not in TARGETS or not raw.isdecimal():
        raise BlockageError("blockage.error.target")
    return kind, int(raw)


def parse_cause(value: str) -> BlockageCause:
    try:
        return BlockageCause(value)
    except ValueError as exc:
        raise BlockageError("blockage.error.cause") from exc


def _free_lots(session: Session) -> list[OrderWork]:
    """Commandes en cours, avec les seuls lots qui ne sont pas déjà déclarés bloqués."""
    held = {b.card_id for b in open_blockages(session)}
    orders = [o.keep(lambda lot: lot.card_id not in held) for o in orders_with_lots(session)]
    return [o for o in orders if o.lots]


def declare(
    session: Session, kind: str, target: int, cause: BlockageCause, *, at: datetime
) -> None:
    if kind == "machine":
        machine = session.get(Machine, target)
        if machine is None or not machine.active:
            raise BlockageError("blockage.error.target")
        set_down(session, machine, at=at, actor=OWNER)
    elif kind == "order":
        order = next((o for o in _free_lots(session) if o.id == target), None)
        if order is None:
            raise BlockageError("blockage.error.target")
        for lot in order.lots:
            open_blockage(session, cause, at=at, actor=OWNER, card_id=lot.card_id)
    else:
        open_blockage(session, cause, at=at, actor=OWNER, **{f"{kind}_id": target})


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
    agent_client: Callable[[], AgentClient],
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["cause_key"] = lambda c: f"blockage.cause.{c}"
    templates.env.globals["hint_key"] = lambda c: f"blockage.hint.{c}"
    templates.env.globals["ask_key"] = lambda c: f"issue.ask.{c}"
    min_batches = settings.median_min_batches

    def base_of(request: Request) -> str:
        return GUIDED if request.url.path.startswith(GUIDED) else ISSUES

    def page(
        request: Request,
        session: Session,
        error: str | None = None,
        cause: str | None = None,
        text: str = "",
    ) -> Response:
        """`cause` : ce qui bloque, une fois choisi ; la question suivante demande où."""
        guided = base_of(request) == GUIDED
        cause = cause if cause in CAUSES else None
        known = machines(session)
        equipped = {m.operation_id for m in known}
        operations = session.query(Operation).order_by(Operation.id).all()
        waiting = session.query(Incident).filter(Incident.status != IncidentStatus.PLANNED)
        ctx = {
            "base": base_of(request),
            "guided": guided,
            "cause": cause,
            "troubles": build_troubles(session, clock()),
            "incidents": waiting.order_by(Incident.id).all() if guided else [],
            "statuses": IncidentStatus,
            "machines": [m for m in known if m.down_since is None],
            # Une opération sans machine notée se déclare encore en entier.
            "operations": [o for o in operations if cause != "machine" or o.id not in equipped],
            "orders": _free_lots(session) if cause and cause != "machine" else [],
            "max_text": MAX_TEXT,
            "text": text,
            "error": error,
        }
        status = 422 if error else 200
        return templates.TemplateResponse(request, "issues.html", ctx, status_code=status)

    @app.get(ISSUES, response_class=HTMLResponse)
    @app.get(GUIDED, response_class=HTMLResponse)
    def show_issues(
        request: Request, souci: str | None = None, erreur: str | None = None
    ) -> Response:
        with factory() as session:
            return page(request, session, erreur if erreur in KNOWN_ERRORS else None, souci)

    @app.post(ISSUES)
    @app.post(GUIDED)
    async def post_issue(request: Request) -> Response:
        form = await read_form(request)
        with factory() as session:
            try:
                kind, target = parse_target(field(form, "target"))
                declare(session, kind, target, parse_cause(field(form, "cause")), at=clock())
                session.commit()
            except BlockageError as err:
                session.rollback()
                return page(request, session, err.key, field(form, "cause"))
        return RedirectResponse(base_of(request), status_code=303)

    @app.post(f"{ISSUES}/regler")
    @app.post(f"{GUIDED}/regler")
    async def post_solved(request: Request) -> Response:
        """Lève les blocages d'une ligne (`blockage`), ou remet une machine en marche."""
        form = await read_form(request)
        with factory() as session:
            for raw in form.get("blockage", []):
                blockage = session.get(Blockage, int(raw)) if raw.isdecimal() else None
                if blockage is None:
                    raise HTTPException(404)
                close_blockage(session, blockage, at=clock(), actor=OWNER)
            for raw in form.get("machine", []):
                machine = session.get(Machine, int(raw)) if raw.isdecimal() else None
                if machine is None:
                    raise HTTPException(404)
                set_running(session, machine, actor=OWNER)
            session.commit()
        return RedirectResponse(base_of(request), status_code=303)

    @app.post(f"{GUIDED}/aucun")
    def post_no_issue() -> Response:
        with factory() as session:
            record_no_issue(session, clock(), actor=OWNER)
            session.commit()
        return RedirectResponse("/journee", status_code=303)

    @app.post(f"{ISSUES}/imprevu")
    @app.post(f"{GUIDED}/imprevu")
    async def post_incident(request: Request) -> Response:
        text = field(await read_form(request), "text")
        with factory() as session:
            try:
                incident = report_incident(
                    session, text, at=clock(), day_incomplete=False, actor=OWNER
                )
                reading = prepare_reading(session, incident, at=clock(), min_batches=min_batches)
                session.commit()
            except IncidentError as err:
                session.rollback()
                return page(request, session, err.key, BlockageCause.OTHER.value, text)
        await run_in_threadpool(read_with_agent, factory, settings, agent_client, reading)
        after = GUIDED if base_of(request) == GUIDED else f"/imprevus/{reading.incident_id}"
        return RedirectResponse(after, status_code=303)
