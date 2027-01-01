"""Écrans « Ouvrières » et « Nouvelle commande » : une question par écran."""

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
from atelier.day import Day, build_day, ensure_operation, split_names, suggested_code
from atelier.i18n import translate
from atelier.llm.port import LanguageModel
from atelier.models import (
    Article,
    Operation,
    Skill,
    Variant,
    Worker,
)
from atelier.orders import (
    get_tech_sheet,
    launch_order,
    save_tech_sheet,
)
from atelier.picks import put_urgent_first
from atelier.planning.service import set_skills
from atelier.punching import (
    CodeTakenError,
    PunchRefusedError,
    SameNameError,
    create_worker,
    exit_in_progress,
    is_present,
)
from atelier.shop import ShopGateway, ShopUnavailableError
from atelier.team import rename_worker, restore_worker, retire_effects, retire_worker
from atelier.variants import (
    article_prefixes,
    piece_name,
    possible_skus,
    read_reference,
    sku_part,
    variant_choices,
)
from atelier.web_forms import FormError, field, read_form, rows
from atelier.web_orders import (
    OWNER,
    check_many,
    check_pieces,
    check_references,
    many_pieces,
    new_article,
    order_from_form,
)
from atelier.works import operation_of, read_works, typed_works, work_choices

DUE_IN_WEEKS = (1, 2, 3)  # échéances proposées ; toute autre date reste possible
OTHER = "autre"
WORKERS = "/ouvrieres"
MOVED = {
    "/journee/equipe": WORKERS,
    "/journee/commandes": "/ordres",
    "/journee/plan": "/plan",
    "/journee/nouvelle-commande": "/ordres/nouveau",
    "/journee/urgence": "/ordres/urgence",
    "/journee/articles": "/ordres/nouveau/articles",
}
Form = dict[str, list[str]]
# Passé d'une question à la suivante dans l'adresse : le retour arrière garde tout.
KEPT = ("sku", "quantity", "due_date", "urgent")
# La couleur et la taille choisies dans les listes, pas encore ajoutées aux pièces.
CHOICE = ("color", "other_color", "size", "other_size", "new_quantity")
# Refus qui se corrigent sur l'écran de la date ; les autres ramènent aux pièces.
ON_DUE_PAGE = {"form.error.due_date", "form.error.past_due", "form.error.many"}


def pieces_in(form: Form) -> int:
    """Total des pièces demandées ; une case illisible, refusée ailleurs, compte pour zéro."""
    quantities = (quantity.strip() for quantity in form.get("quantity", []))
    return sum(int(quantity) for quantity in quantities if quantity.isdecimal())


def with_choice(
    session: Session, shop: ShopGateway, article: Article, form: Form, locale: str
) -> Form:
    """Le formulaire où la couleur et la taille choisies sont devenues une ligne. Leur référence
    est déduite de l'article ; la boutique départage s'il y en a plusieurs."""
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
    name = piece_name(color, size, locale)
    lines = [(sku.strip(), quantity) for sku, quantity in rows(form, "sku", "quantity")]
    prefixes = article_prefixes(session, article, (sku for sku, _ in lines))
    possible = possible_skus(prefixes, color, size)
    found = possible[0]
    if len(possible) > 1:
        found = next((sku for sku in possible if _in_shop(shop, sku)), found)
    quantities = dict(lines)
    if quantities.get(found, "").strip() not in {"", "0"}:
        raise FormError("day.article.error.listed", variant=name)
    quantities[found] = chosen["new_quantity"]
    return {
        **{name: values for name, values in form.items() if name not in CHOICE},
        "sku": list(quantities),
        "quantity": list(quantities.values()),
    }


def _in_shop(shop: ShopGateway, sku: str) -> bool:
    try:
        return shop.check_sku(sku).exists
    except ShopUnavailableError as exc:
        raise FormError("form.error.shop_unavailable") from exc


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
    agent_client: Callable[[], LanguageModel],
    shop: ShopGateway,
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    min_batches = settings.median_min_batches

    def day_view() -> Day:
        with factory() as session:
            return build_day(session, clock(), min_batches=min_batches)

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

    # Ouvrières ------------------------------------------------------------------------
    def team_page(
        request: Request,
        session: Session,
        error: str | None = None,
        typed: Form | None = None,
        opened: int | None = None,
        added: int | None = None,
        retired: int | None = None,
        edited: Form | None = None,
    ) -> Response:
        """`edited` : saisie refusée pour l'ouvrière `opened`, remise dans ses cases."""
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
            "opened": opened,  # ouvrière dont la fiche est dépliée
            "edited": edited or {},
            "gone": session.query(Worker)
            .filter_by(active=False)
            .order_by(Worker.first_name, Worker.id)
            .all(),
            "just_retired": session.get(Worker, retired) if retired is not None else None,
            "added": session.get(Worker, added) if added is not None else None,
        }
        return render(request, "team.html", ctx)

    def in_team(session: Session, worker_id: int) -> Worker:
        worker = get(session, Worker, worker_id)
        if not worker.active:
            raise HTTPException(404)
        return worker

    def save_skills(session: Session, worker: Worker, form: Form) -> None:
        known = {
            operation_of(session, value, settings.locale, actor=OWNER)
            for value in form.get("operation_id", [])
        }
        for new_name in split_names(field(form, "new_operation")):
            known.add(ensure_operation(session, new_name, actor=OWNER).id)
        set_skills(session, worker, known, can_cut=field(form, "can_cut") == "on", actor=OWNER)

    @app.get(WORKERS, response_class=HTMLResponse)
    def show_team(
        request: Request,
        ouverte: int | None = None,
        ajoutee: int | None = None,
        retiree: int | None = None,
    ) -> Response:
        """`ouverte` : ouvrière dont le savoir-faire est montré, depuis une carte de l'assistant ;
        `ajoutee` : celle qui vient d'arriver ou de revenir ; `retiree` : celle qui vient de
        partir."""
        with factory() as session:
            return team_page(request, session, opened=ouverte, added=ajoutee, retired=retiree)

    @app.post(WORKERS)
    async def post_worker(request: Request) -> Response:
        form = await read_form(request)
        with factory() as session:
            try:
                worker = create_worker(
                    session, field(form, "code"), field(form, "first_name"), actor=OWNER
                )
                save_skills(session, worker, form)
                session.commit()
                added = worker.id
            except CodeTakenError:
                session.rollback()
                return team_page(request, session, "workers.error.code_taken", form)
            except SameNameError:
                session.rollback()
                return team_page(request, session, "workers.error.same_name", form)
            except (ValueError, IntegrityError):
                session.rollback()
                return team_page(request, session, "workers.error", form)
        return go(f"{WORKERS}?ajoutee={added}")

    @app.post("/ouvrieres/{worker_id}")
    async def post_worker_skills(request: Request, worker_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            worker = in_team(session, worker_id)
            error = "skills.error"
            try:
                if "first_name" in form:
                    error = "workers.error.first_name"
                    rename_worker(session, worker, field(form, "first_name"), actor=OWNER)
                    error = "skills.error"
                save_skills(session, worker, form)
                session.commit()
            except SameNameError:
                session.rollback()
                error = "workers.error.same_name"
                return team_page(request, session, error, opened=worker_id, edited=form)
            except (ValueError, IntegrityError):
                session.rollback()
                return team_page(request, session, error, opened=worker_id, edited=form)
        return go(WORKERS)

    def retire_page(
        request: Request, session: Session, worker: Worker, error: FormError | None = None
    ) -> Response:
        ctx = {
            "worker": worker,
            "effects": retire_effects(session, worker, clock()),
            "error": error,
        }
        return render(request, "worker_retire.html", ctx)

    @app.get("/ouvrieres/{worker_id}/retirer", response_class=HTMLResponse)
    def show_retire(request: Request, worker_id: int) -> Response:
        with factory() as session:
            worker = get(session, Worker, worker_id)
            return retire_page(request, session, worker) if worker.active else go(WORKERS)

    @app.post("/ouvrieres/{worker_id}/retirer")
    def post_retire(request: Request, worker_id: int) -> Response:
        with factory() as session:
            worker = get(session, Worker, worker_id)
            try:
                retire_worker(
                    session,
                    worker,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except PunchRefusedError as err:
                session.rollback()
                return retire_page(request, session, worker, FormError(err.key))
        return go(f"{WORKERS}?retiree={worker_id}")

    @app.post("/ouvrieres/{worker_id}/reprendre")
    def post_restore(request: Request, worker_id: int) -> Response:
        with factory() as session:
            try:
                restore_worker(session, get(session, Worker, worker_id), actor=OWNER)
                session.commit()
            except SameNameError:
                session.rollback()
                return team_page(request, session, "workers.error.name_taken_since")
        return go(f"{WORKERS}?ajoutee={worker_id}")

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
        return go(WORKERS)

    # Nouvelle commande ---------------------------------------------------------------------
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
        first_piece = not any(read_reference(sku) for sku in lines)
        choice = {name: field(form, name) for name in CHOICE}
        ctx = {
            "article": article,
            "has_steps": sheet is not None and bool(sheet.steps),
            **typed_works(session, typed, settings.locale),
            "lines": [(sku, asked.get(sku, "")) for sku in lines],
            "by_reference": bool(refused) or first_piece,
            "typed_references": list(refused.items()),
            "choice": choice,
            "choice_open": first_piece or any(choice.values()) or bool(field(form, "add")),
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
        other_date = field(form, "other_date") or (due if due != OTHER else "")
        total = pieces_in(form)
        back = {**form, "due_date": [other_date if due == OTHER else due]}
        proposed = {d.isoformat() for d in dates}
        ctx = {
            "article": article,
            "lines": list(zip(form.get("sku", []), form.get("quantity", []), strict=False)),
            "dates": list(zip(DUE_IN_WEEKS, dates, strict=True)),
            "due_date": due if due in proposed or not due else OTHER,
            "other_date": other_date,
            "many": many_pieces(total),
            "confirmed": field(form, "many") == str(total),
            "urgent": field(form, "urgent") == "on",
            "back": urlencode({k: v for k, v in back.items() if k in KEPT}, doseq=True),
            "error": error,
        }
        return render(request, "day_due.html", ctx)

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

    # Adresses d'avant le menu actuel (ADR 0066) : un favori ou un onglet ouvert marche encore.
    @app.get("/journee/equipe")
    @app.get("/journee/commandes")
    @app.get("/journee/plan")
    @app.get("/journee/nouvelle-commande")
    @app.get("/journee/urgence")
    @app.get("/journee/articles/{article_id}")
    def moved(request: Request) -> Response:
        path = request.url.path
        for old, new in MOVED.items():
            path = path.replace(old, new)
        return go(path)

    @app.get("/ordres/nouveau", response_class=HTMLResponse)
    def choose_article(request: Request) -> Response:
        with factory() as session:
            return choice_page(request, session)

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
                article = new_article(session, field(form, "name"))
            except FormError as err:
                session.rollback()
                return choice_page(request, session, err)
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
                chosen = with_choice(session, shop, article, form, settings.locale)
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
                check_many(pieces_in(kept), kept)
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
                if err.key in ON_DUE_PAGE:
                    # Le choix tel quel : « Une autre date » reste cochée, son champ reste ouvert.
                    asked = {**kept, "due_date": form.get("due_date", [])}
                    return due_page(request, article, asked, err)
                return article_page(request, session, article, err, form)
        return go(f"/a-faire?commande={number}")
