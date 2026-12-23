"""Écrans de la démarche guidée (tâche 3.10, ADR 0031) : une question par écran.

Équipe, commandes et soucis sont ici ; ils appellent les mêmes fonctions que les écrans du menu,
donc avec les mêmes contrôles. L'écran du plan guidé est dans `web_plan`, avec l'autre.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.blockages import BlockageError, close_blockage, open_blockage
from atelier.clock import workshop_day
from atelier.config import Settings
from atelier.corrections import CorrectionError, set_presence
from atelier.day import (
    URLS,
    build_day,
    ensure_operation,
    record_no_issue,
    suggested_code,
    unknown_work,
)
from atelier.i18n import translate
from atelier.models import (
    Article,
    Blockage,
    BlockageCause,
    Card,
    CardStatus,
    Incident,
    IncidentStatus,
    Operation,
    OrderStatus,
    ProductionOrder,
    Skill,
    Variant,
    Worker,
)
from atelier.orders import (
    StepInput,
    create_article,
    get_tech_sheet,
    launch_order,
    save_tech_sheet,
    set_urgent,
)
from atelier.picks import put_urgent_first
from atelier.planning.agent import AgentClient
from atelier.planning.incidents import MAX_TEXT, IncidentError, prepare_reading, report_incident
from atelier.planning.service import set_skills
from atelier.punching import create_worker, exit_in_progress, is_present
from atelier.shop import ShopGateway
from atelier.stoppages import build_stoppages
from atelier.web_blockages import parse_cause, parse_target
from atelier.web_forms import FormError, field, read_form, rows, seconds_from_minutes
from atelier.web_incidents import KNOWN_ERRORS, read_with_agent
from atelier.web_orders import OWNER, check_pieces, order_from_form

STEP_ROWS = 5
NEW_VARIANT_ROWS = 3
DUE_IN_WEEKS = (1, 2, 3)  # échéances proposées ; toute autre date reste possible
OTHER_DATE = "autre"
WORKERS = "/ouvrieres"
Form = dict[str, list[str]]
# Passé d'une question à la suivante dans l'adresse : le retour arrière garde tout.
KEPT = ("sku", "quantity", "due_date", "urgent")


def _steps(session: Session, form: Form) -> list[StepInput]:
    """Une opération de la liste ou une nouvelle, avec son temps ; lignes vides ignorées."""
    steps = []
    for op_id, new_name, minutes in rows(form, "operation_id", "new_operation", "minutes"):
        if not (op_id.strip() or new_name.strip() or minutes.strip()):
            continue
        # Une seule des deux cases : sinon on ne sait pas laquelle la propriétaire voulait.
        if bool(op_id.strip()) == bool(new_name.strip()):
            raise FormError("day.error.step")
        try:
            operation_id = (
                int(op_id)
                if op_id.strip()
                else ensure_operation(session, new_name.strip(), actor=OWNER).id
            )
            steps.append(
                StepInput(
                    operation_id=operation_id,
                    estimated_seconds_per_piece=seconds_from_minutes(minutes),
                )
            )
        except (ValueError, ValidationError) as exc:
            raise FormError("day.error.step") from exc
    if not steps:
        raise FormError("day.error.no_step")
    return steps


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
    agent_client: Callable[[], AgentClient],
    shop: ShopGateway,
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    min_batches = settings.median_min_batches
    templates.env.globals["day_step_key"] = lambda step: f"day.step.{step.key}"

    def day_view(current: str | None = None) -> dict[str, Any]:
        with factory() as session:
            return {
                "day": build_day(session, clock(), min_batches=min_batches),
                "current": current,
            }

    # Appelée par l'en-tête commun des quatre écrans.
    templates.env.globals["day_view"] = day_view

    def render(request: Request, name: str, ctx: dict[str, Any]) -> Response:
        status = 422 if ctx.get("error") else 200
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def go(url: str) -> Response:
        return RedirectResponse(url, status_code=303)

    def get[T](session: Session, cls: type[T], pk: int) -> T:
        found = session.get(cls, pk)
        if found is None:
            raise HTTPException(404)
        return found

    def operations(session: Session) -> list[Operation]:
        return session.query(Operation).order_by(Operation.name).all()

    @app.get("/journee")
    def next_screen() -> Response:
        """Reprendre : la première étape à faire, ou le plan si tout est prêt."""
        step = day_view()["day"].next_step
        return RedirectResponse(step.url if step else URLS["plan"], status_code=303)

    # 1. Équipe ------------------------------------------------------------------------
    # Le même écran sous deux adresses : dans la démarche guidée, et « Ouvrières » sous « Plus ».
    def team_page(
        request: Request,
        session: Session,
        error: str | None = None,
        typed: Form | None = None,
        opened: int | None = None,
    ) -> Response:
        base = team_url(request)
        now = clock()
        workers = session.query(Worker).filter_by(active=True).order_by(Worker.first_name).all()
        skills: dict[int, set[int]] = {}
        for skill in session.query(Skill):
            skills.setdefault(skill.worker_id, set()).add(skill.operation_id)
        ctx = {
            "workers": [
                (
                    w,
                    is_present(session, w, now),
                    exit_in_progress(session, w, now) is not None,
                    skills.get(w.id, set()),
                )
                for w in workers
            ],
            "nobody_cuts": bool(workers) and not any(w.can_cut for w in workers),
            "operations": operations(session),
            "code": suggested_code(session),
            "typed": typed or {},
            "error": error,
            "base": base,
            "guided": base == URLS["team"],
            "opened": opened,  # ouvrière dont le savoir-faire est déplié
        }
        return render(request, "team.html", ctx)

    def team_url(request: Request) -> str:
        return URLS["team"] if request.url.path.startswith(URLS["team"]) else WORKERS

    def save_skills(session: Session, worker: Worker, form: Form) -> None:
        known = {int(value) for value in form.get("operation_id", [])}
        if new_name := field(form, "new_operation"):
            known.add(ensure_operation(session, new_name, actor=OWNER).id)
        set_skills(session, worker, known, can_cut=field(form, "can_cut") == "on", actor=OWNER)

    @app.get("/journee/equipe", response_class=HTMLResponse)
    @app.get("/ouvrieres", response_class=HTMLResponse)
    def show_team(request: Request) -> Response:
        with factory() as session:
            return team_page(request, session)

    @app.post("/journee/equipe")
    @app.post("/ouvrieres")
    async def post_worker(request: Request) -> Response:
        form = await read_form(request)
        with factory() as session:
            try:
                worker = create_worker(
                    session, field(form, "code"), field(form, "first_name"), actor=OWNER
                )
                save_skills(session, worker, form)
                session.commit()
            except (ValueError, IntegrityError):
                session.rollback()
                return team_page(request, session, "workers.error", form)
        return go(team_url(request))

    @app.post("/journee/equipe/{worker_id}")
    @app.post("/ouvrieres/{worker_id}")
    async def post_worker_skills(request: Request, worker_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            worker = get(session, Worker, worker_id)
            try:
                save_skills(session, worker, form)
                session.commit()
            except (ValueError, IntegrityError):
                session.rollback()
                return team_page(request, session, "skills.error", opened=worker_id)
        return go(team_url(request))

    @app.post("/journee/equipe/{worker_id}/presence")
    @app.post("/ouvrieres/{worker_id}/presence")
    async def post_presence(request: Request, worker_id: int) -> Response:
        """Présence corrigée en un clic, à l'heure actuelle."""
        choice = field(await read_form(request), "present")
        with factory() as session:
            worker = get(session, Worker, worker_id)
            if choice not in {"oui", "non"}:
                return team_page(request, session, "day.error.presence")
            try:
                set_presence(
                    session,
                    worker.code,
                    choice == "oui",
                    now=clock(),
                    reason=translate(settings.locale, "correction.one_click"),
                    actor=OWNER,
                )
                session.commit()
            except CorrectionError as err:
                session.rollback()
                return team_page(request, session, err.key)
        return go(team_url(request))

    # 2. Commandes ---------------------------------------------------------------------
    def typed_steps(form: Form | None) -> list[tuple[str, ...]]:
        names = ("operation_id", "new_operation", "minutes")
        typed = list(zip(*((form or {}).get(n, []) for n in names), strict=False))
        return typed + [("", "", "")] * (STEP_ROWS - len(typed))

    def orders_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
        typed: Form | None = None,
    ) -> Response:
        waiting = session.query(ProductionOrder).filter(ProductionOrder.status != OrderStatus.DONE)
        orders = waiting.order_by(ProductionOrder.due_date, ProductionOrder.id).all()
        ctx = {
            "drafts": [o for o in orders if o.status is OrderStatus.DRAFT],
            "running": [o for o in orders if o.status is not OrderStatus.DRAFT],
            "articles": session.query(Article).order_by(Article.name).all(),
            "operations": operations(session),
            "unknown_work": unknown_work(session),
            "step_rows": typed_steps(typed),
            "name": field(typed, "name") if typed else "",
            "new_article": typed is not None,
            "error": error,
        }
        return render(request, "day_orders.html", ctx)

    def article_page(
        request: Request,
        session: Session,
        article: Article,
        error: FormError | None = None,
        typed: Form | None = None,
    ) -> Response:
        sheet = get_tech_sheet(session, article)
        known = session.query(Variant).filter_by(article_id=article.id).order_by(Variant.sku).all()
        form = typed or {}
        typed_lines = zip(form.get("sku", []), form.get("quantity", []), strict=False)
        asked = {sku.strip(): quantity for sku, quantity in typed_lines if sku.strip()}
        known_skus = [v.sku for v in known]
        new = [(sku, quantity) for sku, quantity in asked.items() if sku not in known_skus]
        ctx = {
            "article": article,
            "has_steps": sheet is not None and bool(sheet.steps),
            "operations": operations(session),
            "step_rows": typed_steps(typed),
            "lines": [(sku, asked.get(sku, "")) for sku in known_skus],
            "new_lines": new + [("", "")] * (NEW_VARIANT_ROWS - len(new)),
            "new_open": bool(new) or not known_skus,
            "due_date": field(form, "due_date"),
            "urgent": field(form, "urgent") == "on",
            "error": error,
        }
        return render(request, "day_article.html", ctx)

    def due_page(
        request: Request,
        article: Article,
        form: Form,
        error: FormError | None = None,
    ) -> Response:
        """Dernière question : pour quand ? Les pièces choisies sont rappelées et renvoyées."""
        today = workshop_day(clock())
        dates = [today + timedelta(weeks=weeks) for weeks in DUE_IN_WEEKS]
        due = field(form, "due_date")
        proposed = {d.isoformat() for d in dates}
        ctx = {
            "article": article,
            "lines": list(zip(form.get("sku", []), form.get("quantity", []), strict=False)),
            "dates": list(zip(DUE_IN_WEEKS, dates, strict=True)),
            "due_date": due if due in proposed or not due else OTHER_DATE,
            "other_date": field(form, "other_date") or (due if due != OTHER_DATE else ""),
            "urgent": field(form, "urgent") == "on",
            "back": urlencode({k: v for k, v in form.items() if k in KEPT}, doseq=True),
            "error": error,
        }
        return render(request, "day_due.html", ctx)

    def ordered(session: Session, article: Article, form: Form) -> Form:
        """Le formulaire sans les variantes connues laissées à zéro : elles ne sont pas
        commandées. « Une autre date » est remplacée par la date écrite à côté."""
        known = {v.sku for v in session.query(Variant).filter_by(article_id=article.id)}
        lines = [
            (sku.strip(), quantity.strip())
            for sku, quantity in rows(form, "sku", "quantity")
            if quantity.strip() not in {"", "0"} or sku.strip() not in known | {""}
        ]
        due = field(form, "due_date")
        return {
            **form,
            "sku": [sku for sku, _ in lines],
            "quantity": [quantity for _, quantity in lines],
            "due_date": [field(form, "other_date") if due == OTHER_DATE else due],
        }

    def order_step(request: Request) -> Form:
        """Ce que l'écran précédent a passé dans l'adresse."""
        return {name: request.query_params.getlist(name) for name in KEPT}

    @app.get("/journee/nouvelle-commande", response_class=HTMLResponse)
    def choose_article(request: Request) -> Response:
        with factory() as session:
            articles = session.query(Article).order_by(Article.name).all()
            return render(request, "day_new_order.html", {"articles": articles})

    @app.get("/journee/commandes", response_class=HTMLResponse)
    def show_orders(request: Request) -> Response:
        with factory() as session:
            return orders_page(request, session)

    def save_steps(session: Session, article: Article, form: Form) -> None:
        sheet = get_tech_sheet(session, article)
        steps = _steps(session, form)
        try:
            save_tech_sheet(
                session,
                article,
                instructions=sheet.instructions if sheet else "",
                steps=steps,
                actor=OWNER,
            )
        except ValueError as exc:
            raise FormError("day.error.twice") from exc

    @app.post("/journee/articles")
    async def post_article(request: Request) -> Response:
        form = await read_form(request)
        with factory() as session:
            try:
                try:
                    article = create_article(session, field(form, "name"), actor=OWNER)
                except ValueError as exc:
                    raise FormError("form.error.article_name") from exc
                save_steps(session, article, form)
                session.commit()
            except FormError as err:
                session.rollback()
                return orders_page(request, session, err, form)
            return go(f"/journee/articles/{article.id}")

    @app.get("/journee/articles/{article_id}", response_class=HTMLResponse)
    def show_article(request: Request, article_id: int) -> Response:
        with factory() as session:
            article = get(session, Article, article_id)
            return article_page(request, session, article, typed=order_step(request))

    @app.post("/journee/articles/{article_id}/fiche")
    async def post_steps(request: Request, article_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            article = get(session, Article, article_id)
            try:
                save_steps(session, article, form)
                session.commit()
            except FormError as err:
                session.rollback()
                return article_page(request, session, article, err, form)
        return go(f"/journee/articles/{article_id}")

    @app.post("/journee/articles/{article_id}/pieces")
    async def post_pieces(request: Request, article_id: int) -> Response:
        """Contrôle les pièces avant de demander la date ; rien n'est encore enregistré."""
        form = await read_form(request)
        with factory() as session:
            article = get(session, Article, article_id)
            try:
                kept = ordered(session, article, form)
                check_pieces(session, shop, article, kept)
            except FormError as err:
                return article_page(request, session, article, err, form)
        query = urlencode({name: kept.get(name, []) for name in KEPT}, doseq=True)
        return go(f"/journee/articles/{article_id}/date?{query}")

    @app.get("/journee/articles/{article_id}/date", response_class=HTMLResponse)
    def show_due(request: Request, article_id: int) -> Response:
        form = order_step(request)
        with factory() as session:
            article = get(session, Article, article_id)
            if not form["sku"]:
                return go(f"/journee/articles/{article_id}")
            return due_page(request, article, form)

    @app.post("/journee/articles/{article_id}/commande")
    async def post_order(request: Request, article_id: int) -> Response:
        """Crée l'ordre et le lance d'un seul geste : tout ou rien."""
        form = await read_form(request)
        with factory() as session:
            article = get(session, Article, article_id)
            try:
                kept = ordered(session, article, form)
                order = order_from_form(session, shop, article, kept, workshop_day(clock()))
                try:
                    launch_order(session, order, actor=OWNER)
                except ValueError as exc:
                    raise FormError("form.error.launch") from exc
                session.commit()
                if order.urgent:
                    put_urgent_first(session, workshop_day(clock()), order.id, actor=OWNER)
                number = order.id
            except FormError as err:
                session.rollback()
                if err.key in {"form.error.due_date", "form.error.past_due"}:
                    return due_page(request, article, kept, err)
                return article_page(request, session, article, err, form)
        return go(f"/a-faire?commande={number}")

    @app.post("/journee/ordres/{order_id}/lancer")
    def post_launch(request: Request, order_id: int) -> Response:
        with factory() as session:
            order = get(session, ProductionOrder, order_id)
            try:
                launch_order(session, order, actor=OWNER)
                if order.urgent:
                    put_urgent_first(session, workshop_day(clock()), order.id, actor=OWNER)
                session.commit()
            except ValueError:
                session.rollback()
                return orders_page(request, session, FormError("form.error.launch"))
        return go(URLS["orders"])

    @app.post("/journee/ordres/{order_id}/urgence")
    async def post_urgent(request: Request, order_id: int) -> Response:
        choice = field(await read_form(request), "urgent")
        with factory() as session:
            order = get(session, ProductionOrder, order_id)
            try:
                if choice not in {"oui", "non"}:
                    raise ValueError(choice)
                set_urgent(session, order, choice == "oui", actor=OWNER)
                if order.urgent:
                    put_urgent_first(session, workshop_day(clock()), order.id, actor=OWNER)
                session.commit()
            except ValueError:
                session.rollback()
                return orders_page(request, session, FormError("day.error.urgent"))
        return go(URLS["orders"])

    # 3. Un souci ? --------------------------------------------------------------------
    def issues_page(
        request: Request, session: Session, error: str | None = None, text: str = ""
    ) -> Response:
        unfinished = session.query(Card).filter(Card.status != CardStatus.DONE)
        incidents = session.query(Incident).filter(Incident.status != IncidentStatus.PLANNED)
        ctx = {
            "stopped": build_stoppages(session, clock()),
            "incidents": incidents.order_by(Incident.id).all(),
            "statuses": IncidentStatus,
            "operations": operations(session),
            "cards": unfinished.order_by(Card.id).all(),
            "causes": [c.value for c in BlockageCause],
            "max_text": MAX_TEXT,
            "text": text,
            "error": error,
        }
        return render(request, "day_issues.html", ctx)

    @app.get("/journee/soucis", response_class=HTMLResponse)
    def show_issues(request: Request, erreur: str | None = None) -> Response:
        with factory() as session:
            return issues_page(request, session, erreur if erreur in KNOWN_ERRORS else None)

    @app.post("/journee/soucis/aucun")
    def post_no_issue() -> Response:
        with factory() as session:
            record_no_issue(session, clock(), actor=OWNER)
            session.commit()
        return go("/journee")

    @app.post("/journee/soucis/blocage")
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
                return issues_page(request, session, err.key)
        return go(URLS["issues"])

    @app.post("/journee/soucis/blocages/{blockage_id}/lever")
    def post_close(blockage_id: int) -> Response:
        with factory() as session:
            close_blockage(session, get(session, Blockage, blockage_id), at=clock(), actor=OWNER)
            session.commit()
        return go(URLS["issues"])

    @app.post("/journee/soucis/imprevu")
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
                return issues_page(request, session, err.key, text)
        await run_in_threadpool(read_with_agent, factory, settings, agent_client, reading)
        return go(URLS["issues"])
