"""Écrans de la démarche guidée (tâche 3.10, ADR 0031) : une question par écran.

Équipe et commandes sont ici ; ils appellent les mêmes fonctions que les écrans du menu,
donc avec les mêmes contrôles. L'écran du plan guidé est dans `web_plan`, avec l'autre.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.board import without_task
from atelier.clock import workshop_day
from atelier.config import Settings
from atelier.corrections import CorrectionError, set_presence
from atelier.day import (
    URLS,
    build_day,
    ensure_operation,
    suggested_code,
    unknown_work,
)
from atelier.i18n import translate
from atelier.models import (
    CLOSED_ORDERS,
    Article,
    Operation,
    OrderStatus,
    ProductionOrder,
    Skill,
    Variant,
    Worker,
)
from atelier.orders import (
    create_article,
    get_tech_sheet,
    launch_order,
    save_tech_sheet,
    set_urgent,
)
from atelier.picks import put_urgent_first
from atelier.planning.agent import AgentClient
from atelier.planning.service import set_skills
from atelier.punching import SameNameError, create_worker, exit_in_progress, is_present
from atelier.shop import ShopGateway, ShopUnavailableError
from atelier.variants import piece_name, possible_skus, read_reference, sku_part, variant_choices
from atelier.web_forms import FormError, field, read_form, rows
from atelier.web_orders import OWNER, check_pieces, check_references, order_from_form
from atelier.works import operation_of, read_works, typed_works, work_choices

DUE_IN_WEEKS = (1, 2, 3)  # échéances proposées ; toute autre date reste possible
OTHER = "autre"
WORKERS = "/ouvrieres"
Form = dict[str, list[str]]
# Passé d'une question à la suivante dans l'adresse : le retour arrière garde tout.
KEPT = ("sku", "quantity", "due_date", "urgent")
# La couleur et la taille choisies dans les listes, pas encore ajoutées aux pièces.
CHOICE = ("color", "other_color", "size", "other_size", "new_quantity")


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
    # Le même écran sous deux adresses : dans la démarche guidée, et « Ouvrières » dans le menu.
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
            "idle": {w.id for w in without_task(session, now)},
            "nobody_cuts": bool(workers) and not any(w.can_cut for w in workers),
            "operations": operations(session),
            "work_choices": work_choices(session, settings.locale),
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
        known = {
            operation_of(session, value, settings.locale, actor=OWNER)
            for value in form.get("operation_id", [])
        }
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
            except SameNameError:
                session.rollback()
                return team_page(request, session, "workers.error.same_name", form)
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
    def orders_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
    ) -> Response:
        waiting = session.query(ProductionOrder).filter(
            ProductionOrder.status.not_in(CLOSED_ORDERS)
        )
        orders = waiting.order_by(ProductionOrder.due_date, ProductionOrder.id).all()
        ctx = {
            "drafts": [o for o in orders if o.status is OrderStatus.DRAFT],
            "running": [o for o in orders if o.status is not OrderStatus.DRAFT],
            "articles": session.query(Article).order_by(Article.name).all(),
            "unknown_work": unknown_work(session),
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
        listed = {*(v.sku for v in known), *form.get("listed", [])}
        # Une référence refusée reste dans son champ ; acceptée, elle devient une ligne.
        refused = {sku: q for sku, q in asked.items() if sku not in listed} if error else {}
        skus = list(dict.fromkeys([*(v.sku for v in known), *asked]))
        lines = [sku for sku in skus if sku not in refused]
        by_choice = any(read_reference(sku) for sku in lines)
        choice = {name: field(form, name) for name in CHOICE}
        ctx = {
            "article": article,
            "has_steps": sheet is not None and bool(sheet.steps),
            **typed_works(session, typed, settings.locale),
            "lines": [(sku, asked.get(sku, "")) for sku in lines],
            "by_reference": bool(refused) or not by_choice,
            "typed_references": list(refused.items()),
            "by_choice": by_choice,
            "choice": choice,
            "choice_open": any(choice.values()) or bool(field(form, "add")),
            **variant_choices(session, settings.locale),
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
            "due_date": due if due in proposed or not due else OTHER,
            "other_date": field(form, "other_date") or (due if due != OTHER else ""),
            "urgent": field(form, "urgent") == "on",
            "back": urlencode({k: v for k, v in form.items() if k in KEPT}, doseq=True),
            "error": error,
        }
        return render(request, "day_due.html", ctx)

    def with_choice(session: Session, article: Article, form: Form) -> Form:
        """Le formulaire où la couleur et la taille choisies sont devenues une ligne. Leur
        référence est déduite de celles de l'article, puis vérifiée par la boutique."""
        chosen = {name: field(form, name) for name in CHOICE}
        # « Une autre… » abandonnée : son champ est caché, ce qu'il contient ne compte plus.
        if not any(chosen[name] for name in ("color", "size", "new_quantity")):
            return form
        color, size = (
            sku_part(chosen[f"other_{name}"]) if chosen[name] == OTHER else chosen[name]
            for name in ("color", "size")
        )
        if not color or not size:
            raise FormError("day.article.error.choose")
        name = piece_name(color, size, settings.locale)
        lines = [(sku.strip(), quantity) for sku, quantity in rows(form, "sku", "quantity")]
        known = [v.sku for v in session.query(Variant).filter_by(article_id=article.id)]
        possible = possible_skus([*known, *(sku for sku, _ in lines)], color, size)
        found = next((sku for sku in possible if in_shop(sku)), None)
        if found is None:
            raise FormError("day.article.error.not_in_shop", variant=name)
        quantities = dict(lines)
        if quantities.get(found, "").strip() not in {"", "0"}:
            raise FormError("day.article.error.listed", variant=name)
        quantities[found] = chosen["new_quantity"]
        return {
            **{name: values for name, values in form.items() if name not in CHOICE},
            "sku": list(quantities),
            "quantity": list(quantities.values()),
        }

    def in_shop(sku: str) -> bool:
        try:
            return shop.check_sku(sku).exists
        except ShopUnavailableError as exc:
            raise FormError("form.error.shop_unavailable") from exc

    def ordered(session: Session, article: Article, form: Form) -> Form:
        """Le formulaire sans les lignes affichées laissées à zéro : elles ne sont pas
        commandées. « Une autre date » est remplacée par la date écrite à côté."""
        known = {v.sku for v in session.query(Variant).filter_by(article_id=article.id)}
        known |= set(form.get("listed", []))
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
            "due_date": [field(form, "other_date") if due == OTHER else due],
        }

    def order_step(request: Request) -> Form:
        """Ce que l'écran précédent a passé dans l'adresse."""
        return {name: request.query_params.getlist(name) for name in KEPT}

    def choice_page(request: Request, session: Session, error: FormError | None = None) -> Response:
        articles = session.query(Article).order_by(Article.name).all()
        return render(request, "day_new_order.html", {"articles": articles, "error": error})

    # Adresses d'avant l'entrée « Commandes » du menu : un favori ou un onglet ouvert marche encore.
    @app.get("/journee/nouvelle-commande")
    @app.get("/journee/urgence")
    @app.get("/journee/articles/{article_id}")
    def moved(request: Request) -> Response:
        path = request.url.path.replace("/journee/nouvelle-commande", "/ordres/nouveau")
        path = path.replace("/journee/articles", "/ordres/nouveau/articles")
        return go(path.replace("/journee/urgence", "/ordres/urgence"))

    @app.get("/ordres/nouveau", response_class=HTMLResponse)
    def choose_article(request: Request) -> Response:
        with factory() as session:
            return choice_page(request, session)

    @app.get("/journee/commandes", response_class=HTMLResponse)
    def show_orders(request: Request) -> Response:
        with factory() as session:
            return orders_page(request, session)

    def save_steps(session: Session, article: Article, form: Form) -> None:
        sheet = get_tech_sheet(session, article)
        steps = read_works(session, form, settings.locale, actor=OWNER)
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

    @app.post("/ordres/nouveau/articles")
    async def post_article(request: Request) -> Response:
        """Le nom seul ; l'écran suivant demande les travaux, puis les pièces."""
        form = await read_form(request)
        with factory() as session:
            try:
                article = create_article(session, field(form, "name"), actor=OWNER)
            except ValueError:
                session.rollback()
                return choice_page(request, session, FormError("form.error.article_name"))
            session.commit()
            return go(f"/ordres/nouveau/articles/{article.id}")

    @app.get("/ordres/nouveau/articles/{article_id}", response_class=HTMLResponse)
    def show_article(request: Request, article_id: int) -> Response:
        with factory() as session:
            article = get(session, Article, article_id)
            return article_page(request, session, article, typed=order_step(request))

    @app.post("/ordres/nouveau/articles/{article_id}/fiche")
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
        return go(f"/ordres/nouveau/articles/{article_id}")

    @app.post("/ordres/nouveau/articles/{article_id}/pieces")
    async def post_pieces(request: Request, article_id: int) -> Response:
        """Contrôle les pièces avant de demander la date ; rien n'est encore enregistré."""
        form = await read_form(request)
        with factory() as session:
            article = get(session, Article, article_id)
            try:
                chosen = with_choice(session, article, form)
                if field(form, "add"):
                    typed = {sku: 1 for sku in map(str.strip, chosen.get("sku", [])) if sku}
                    if typed:
                        check_references(session, shop, article, typed)
                    return article_page(request, session, article, typed=chosen)
                kept = ordered(session, article, chosen)
                check_pieces(session, shop, article, kept)
            except FormError as err:
                return article_page(request, session, article, err, form)
        query = urlencode({name: kept.get(name, []) for name in KEPT}, doseq=True)
        return go(f"/ordres/nouveau/articles/{article_id}/date?{query}")

    @app.get("/ordres/nouveau/articles/{article_id}/date", response_class=HTMLResponse)
    def show_due(request: Request, article_id: int) -> Response:
        form = order_step(request)
        with factory() as session:
            article = get(session, Article, article_id)
            if not form["sku"]:
                return go(f"/ordres/nouveau/articles/{article_id}")
            return due_page(request, article, form)

    @app.post("/ordres/nouveau/articles/{article_id}/commande")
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
