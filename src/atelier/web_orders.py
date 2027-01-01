"""Écrans de saisie de la propriétaire : opérations, fiches techniques, ordres (tâche 1.3).

Les formulaires sont lus avec la bibliothèque standard (`application/x-www-form-urlencoded`),
sans dépendance nouvelle. Les messages viennent du catalogue.
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.clock import to_local, utc_now, workshop_day
from atelier.cutting import MAX_CUT
from atelier.day import (
    KnownNameError,
    article_named,
    ensure_operation,
    operation_named,
    rename_article,
    rename_operation,
    split_names,
    unknown_work,
)
from atelier.models import (
    CLOSED_ORDERS,
    PRODUCING,
    Article,
    Card,
    CardKind,
    Operation,
    OrderStatus,
    OrderStep,
    ProductionOrder,
    ReworkResult,
    Shipment,
    ShipmentStatus,
    TechSheetStep,
    Variant,
)
from atelier.orders import (
    FrozenOrderError,
    StepInput,
    UnknownSkuError,
    create_article,
    create_order,
    get_tech_sheet,
    launch_order,
    save_tech_sheet,
    set_urgent,
    update_order_steps,
    verify_quantities,
)
from atelier.picks import put_urgent_first
from atelier.punching import operation_time
from atelier.quality import (
    DefectCount,
    DefectRefusedError,
    cancel_last_defects,
    last_defects,
    record_defects,
)
from atelier.rework import (
    ReworkRefusedError,
    awaits_result,
    create_rework,
    record_result,
    rework_cards,
)
from atelier.shipments import (
    ShipmentChoice,
    ShipmentRefusedError,
    defect_totals,
    keep_unknown_pieces,
    kept_pieces,
    pending_shipment,
    ready_to_ship,
    send_and_update,
    surplus,
    validate_shipment,
)
from atelier.shop import (
    ShopGateway,
    ShopUnavailableError,
)
from atelier.web_forms import FormError, minutes_text, rows, seconds_from_minutes
from atelier.web_forms import field as _one
from atelier.web_forms import read_form as _form
from atelier.works import operation_of, read_works, typed_works, work_choices

OWNER = "owner"
EMPTY_ROWS = 5
RECENT_SHIPMENTS = 20
# À partir de ce total, une commande ne se lance qu'après « Oui, c'est bien ce nombre ».
MANY_PIECES = 500


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise FormError("form.error.number") from exc


def _steps(form: dict[str, list[str]], operation: Callable[[str], int]) -> list[StepInput]:
    """`operation` : numéro de l'opération choisie dans la liste."""
    steps = []
    for op, minutes in rows(form, "operation_id", "minutes"):
        if not op.strip() and not minutes.strip():
            continue
        try:
            seconds = seconds_from_minutes(minutes)
        except ValueError as exc:
            raise FormError("form.error.number") from exc
        try:
            steps.append(StepInput(operation_id=operation(op), estimated_seconds_per_piece=seconds))
        except ValidationError as exc:
            raise FormError("form.error.estimate") from exc
    return steps


def _shown_steps(steps: Iterable[TechSheetStep | OrderStep]) -> list[tuple[str, str]]:
    return [(str(s.operation_id), minutes_text(s.estimated_seconds_per_piece)) for s in steps]


def _typed_steps(form: dict[str, list[str]]) -> list[tuple[str, str]]:
    typed = zip(form.get("operation_id", []), form.get("minutes", []), strict=False)
    return [(op, minutes) for op, minutes in typed if op.strip() or minutes.strip()]


def _quantities(form: dict[str, list[str]]) -> dict[str, int]:
    quantities: dict[str, int] = {}
    for sku, qty in rows(form, "sku", "quantity"):
        sku = sku.strip()
        if not sku and not qty.strip():
            continue
        if not sku or sku in quantities:
            raise FormError("form.error.line")
        quantities[sku] = _int(qty)
    if not quantities or any(q <= 0 for q in quantities.values()):
        raise FormError("form.error.quantity")
    # Même limite qu'à la coupe : une commande plus grande ne pourrait pas être coupée.
    if any(q > MAX_CUT for q in quantities.values()):
        raise FormError("form.error.too_many", max=MAX_CUT)
    return quantities


def many_pieces(total: int) -> int | None:
    """Le total à faire confirmer avant de lancer, ou None s'il est habituel."""
    return total if total >= MANY_PIECES else None


def check_many(total: int, form: dict[str, list[str]]) -> None:
    """Le total confirmé est celui de la commande : s'il a changé, on redemande."""
    many = many_pieces(total)
    if many is not None and _one(form, "many") != str(many):
        raise FormError("form.error.many", count=many)


def ship_choice(session: Session, order: ProductionOrder) -> dict[str, Any]:
    """Boutons d'envoi : avec un surplus, la commande seule ou tout (décision du 13 décembre)."""
    ready = ready_to_ship(session, order)
    extra = surplus(session, order)
    skus = {line.variant_id: line.variant.sku for line in order.lines}
    return {
        "surplus": [(skus[v], q) for v, q in extra.items()],
        "send_order": sum(ready.values()) - sum(extra.values()),
        "send_all": sum(ready.values()),
    }


def arrived_shipment(
    session: Session, shipment_id: int | None, order: ProductionOrder | None = None
) -> Shipment | None:
    """L'envoi à confirmer, seulement si la boutique l'a reçu ; `order` : de cette commande."""
    shipment = session.get(Shipment, shipment_id) if shipment_id is not None else None
    if shipment is None or shipment.status is not ShipmentStatus.SENT:
        return None
    return shipment if order is None or shipment.order_id == order.id else None


def noted_defects(session: Session, order: ProductionOrder | None) -> dict[str, Any] | None:
    """La dernière saisie de pièces abîmées de cette commande, à confirmer."""
    entry = (last_defects(session, order) or []) if order is not None else []
    if not entry:
        return None
    return {
        "order": order,
        "rework": sum(d.rework for d in entry),
        "scrap": sum(d.scrap for d in entry),
    }


def new_article(session: Session, name: str) -> Article:
    if (known := article_named(session, name)) is not None:
        raise FormError("form.error.article_known", name=known.name)
    try:
        return create_article(session, name, actor=OWNER)
    except ValueError as exc:
        raise FormError("form.error.article_name") from exc


def new_operations(session: Session, text: str) -> None:
    """Un nom, ou plusieurs séparés par des virgules ; le code interne se déduit du nom."""
    names = split_names(text)
    if not names:
        raise FormError("form.error.operation")
    for name in names:
        if (known := operation_named(session, name)) is not None:
            raise FormError("form.error.operation_known", name=known.name)
        ensure_operation(session, name, actor=OWNER)


def renamed_operation(session: Session, operation: Operation, name: str) -> None:
    if len(split_names(name)) > 1:
        raise FormError("operations.error.one_name")
    try:
        rename_operation(session, operation, name, actor=OWNER)
    except KnownNameError as exc:
        raise FormError("form.error.operation_known", name=exc.name) from exc
    except ValueError as exc:
        raise FormError("form.error.operation") from exc


def renamed_article(session: Session, article: Article, name: str) -> None:
    try:
        rename_article(session, article, name, actor=OWNER)
    except KnownNameError as exc:
        raise FormError("form.error.article_known", name=exc.name) from exc
    except ValueError as exc:
        raise FormError("form.error.article_name") from exc


def choice_of(form: dict[str, list[str]]) -> ShipmentChoice | None:
    raw = _one(form, "choix")
    return ShipmentChoice(raw) if raw in ShipmentChoice.__members__.values() else None


def order_from_form(
    session: Session,
    shop: ShopGateway,
    article: Article,
    form: dict[str, list[str]],
    today: date,
) -> ProductionOrder:
    """Ordre en brouillon lu dans un formulaire ; tout refus devient un message du catalogue.
    Échéance déjà passée refusée, comme dans le chat (décision du 13 décembre 2026)."""
    try:
        due = date.fromisoformat(_one(form, "due_date"))
    except ValueError as exc:
        raise FormError("form.error.due_date") from exc
    if due < today:
        raise FormError("form.error.past_due")
    quantities, urgent = _quantities(form), _one(form, "urgent") == "on"
    with refusals():
        return create_order(session, shop, article, quantities, due, urgent=urgent, actor=OWNER)


def check_pieces(
    session: Session, shop: ShopGateway, article: Article, form: dict[str, list[str]]
) -> None:
    """Mêmes contrôles des pièces qu'à la création, sans rien écrire."""
    check_references(session, shop, article, _quantities(form))


def check_references(
    session: Session, shop: ShopGateway, article: Article, quantities: dict[str, int]
) -> None:
    with refusals():
        verify_quantities(session, shop, article, quantities)


@contextmanager
def refusals() -> Iterator[None]:
    try:
        yield
    except FormError:
        raise
    except UnknownSkuError as err:
        raise FormError("form.error.unknown_reference", skus=", ".join(err.skus)) from err
    except ShopUnavailableError as err:
        raise FormError("form.error.shop_unavailable") from err
    except ValueError as err:
        raise FormError("form.error.other_article") from err


def _number(form: dict[str, list[str]], name: str, error: str) -> int:
    try:
        return int(_one(form, name))
    except ValueError as exc:
        raise FormError(error) from exc


def _typed_defects(form: dict[str, list[str]] | None) -> dict[str, tuple[str, str]]:
    """Saisie refusée, remise dans ses cases : variante -> (à retoucher, à jeter)."""
    columns = [(form or {}).get(name, []) for name in ("variant_id", "rework", "scrap")]
    return {variant: (rework, scrap) for variant, rework, scrap in zip(*columns, strict=False)}


def _defects(form: dict[str, list[str]]) -> dict[int, DefectCount]:
    """Une ligne par variante ; une case vide vaut zéro."""
    counts: dict[int, DefectCount] = {}
    for line in rows(form, "variant_id", "ready", "rework", "scrap"):
        try:
            variant_id, ready, rework, scrap = (int(value.strip() or 0) for value in line)
        except ValueError as exc:
            raise FormError("quality.error.quantity") from exc
        counts[variant_id] = DefectCount(ready=ready, rework=rework, scrap=scrap)
    return counts


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    shop: ShopGateway,
    *,
    min_batches: int = 5,
    clock: Callable[[], datetime] = utc_now,
    locale: str = "fr",
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.globals["order_status_key"] = lambda s: f"order_status.{s.value}"
    templates.env.globals["shipment_status_key"] = lambda s: f"shipment.status.{s.value}"
    templates.env.globals["awaits_result"] = awaits_result
    templates.env.filters["minutes"] = minutes_text
    # Recette, point 9 : l'ordre à rendre aujourd'hui se voit.
    templates.env.globals["due_today"] = lambda day: day == workshop_day(clock())
    templates.env.globals["local_time"] = lambda at: to_local(at).strftime("%d/%m/%Y %H:%M")

    @contextmanager
    def db() -> Iterator[Session]:
        with factory() as session:
            yield session

    def render(request: Request, name: str, ctx: dict[str, Any], status: int = 200) -> Response:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    def see_other(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    def _get[T](session: Session, cls: type[T], pk: int) -> T:
        obj = session.get(cls, pk)
        if obj is None:
            raise HTTPException(404)
        return obj

    # Opérations ----------------------------------------------------------
    def operations_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
        typed: str = "",
        opened: int | None = None,
    ) -> Response:
        """`opened` : opération dont le nouveau nom, `typed`, vient d'être refusé."""
        ops = session.query(Operation).order_by(Operation.name).all()
        ctx = {"operations": ops, "error": error, "typed": typed, "opened": opened}
        return render(request, "operations.html", ctx, 422 if error else 200)

    @app.get("/operations", response_class=HTMLResponse)
    def list_operations(request: Request) -> Response:
        with db() as session:
            return operations_page(request, session)

    @app.post("/operations")
    async def add_operation(request: Request) -> Response:
        form = await _form(request)
        with db() as session:
            try:
                new_operations(session, _one(form, "name"))
                session.commit()
            except FormError as err:
                session.rollback()
                return operations_page(request, session, err, _one(form, "name"))
            except IntegrityError:  # ajoutée en même temps depuis un autre écran
                session.rollback()
                error = FormError("form.error.operation_known", name=_one(form, "name"))
                return operations_page(request, session, error, _one(form, "name"))
        return see_other("/operations")

    @app.post("/operations/{operation_id}/nom")
    async def post_operation_name(request: Request, operation_id: int) -> Response:
        name = _one(await _form(request), "name")
        with db() as session:
            try:
                renamed_operation(session, _get(session, Operation, operation_id), name)
                session.commit()
            except FormError as err:
                session.rollback()
                return operations_page(request, session, err, name, operation_id)
        return see_other("/operations")

    def chosen_work(session: Session) -> Callable[[str], int]:
        def number(value: str) -> int:
            try:
                return operation_of(session, value, locale, actor=OWNER)
            except ValueError as exc:
                raise FormError("form.error.number") from exc

        return number

    # Articles et fiches --------------------------------------------------
    def articles_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
        ready: int | None = None,
    ) -> Response:
        """`ready` : article dont les travaux viennent d'être enregistrés."""
        ctx = {
            "articles": session.query(Article).order_by(Article.name).all(),
            "ready": session.get(Article, ready) if ready is not None else None,
            "error": error,
        }
        return render(request, "articles.html", ctx, 422 if error else 200)

    @app.get("/articles", response_class=HTMLResponse)
    def list_articles(request: Request, pret: int | None = None) -> Response:
        with db() as session:
            return articles_page(request, session, ready=pret)

    @app.post("/articles")
    async def add_article(request: Request) -> Response:
        form = await _form(request)
        with db() as session:
            try:
                article = new_article(session, _one(form, "name"))
            except FormError as err:
                session.rollback()
                return articles_page(request, session, err)
            session.commit()
            return see_other(f"/articles/{article.id}/fiche")

    def sheet_page(
        request: Request,
        session: Session,
        article: Article,
        error: FormError | None = None,
        typed: dict[str, list[str]] | None = None,
    ) -> Response:
        sheet = get_tech_sheet(session, article)
        ctx = {
            "article": article,
            "name": _one(typed, "name") if typed and "name" in typed else article.name,
            "instructions": sheet.instructions if sheet else "",
            "steps": list(sheet.steps) if sheet else [],
            "typed_steps": _shown_steps(sheet.steps) if sheet else [],
            **typed_works(session, typed, locale),
            "empty_rows": EMPTY_ROWS,
            "error": error,
        }
        return render(request, "tech_sheet.html", ctx, 422 if error else 200)

    @app.get("/articles/{article_id}/fiche", response_class=HTMLResponse)
    def show_sheet(request: Request, article_id: int) -> Response:
        with db() as session:
            return sheet_page(request, session, _get(session, Article, article_id))

    @app.post("/articles/{article_id}/fiche")
    async def post_sheet(request: Request, article_id: int) -> Response:
        form = await _form(request)
        with db() as session:
            article = _get(session, Article, article_id)
            before = get_tech_sheet(session, article)
            first = before is None or not before.steps
            try:
                if "name" in form:
                    renamed_article(session, article, _one(form, "name"))
                save_tech_sheet(
                    session,
                    article,
                    instructions=_one(form, "instructions"),
                    steps=read_works(session, form, locale, actor=OWNER)
                    if "new_operation" in form  # première saisie : `_works.html`
                    else _steps(form, chosen_work(session)),
                    actor=OWNER,
                )
            except FormError as err:
                session.rollback()
                return sheet_page(request, session, article, err, form)
            except ValueError:
                session.rollback()
                return sheet_page(request, session, article, FormError("form.error.steps"))
            session.commit()
        return see_other(
            f"/articles?pret={article_id}" if first else f"/articles/{article_id}/fiche"
        )

    # Ordres --------------------------------------------------------------
    def orders_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
        values: dict[str, list[str]] | None = None,
    ) -> Response:
        ctx = {
            "orders": session.query(ProductionOrder).order_by(ProductionOrder.id.desc()).all(),
            "articles": session.query(Article).order_by(Article.name).all(),
            "empty_rows": EMPTY_ROWS,
            "variants": session.query(Variant)
            .join(Article)
            .order_by(Article.name, Variant.sku)
            .all(),
            "unknown_work": unknown_work(session),
            "error": error,
            "values": values or {},
        }
        return render(request, "orders.html", ctx, 422 if error else 200)

    @app.get("/ordres", response_class=HTMLResponse)
    def list_orders(request: Request) -> Response:
        with db() as session:
            return orders_page(request, session)

    @app.post("/ordres")
    async def add_order(request: Request) -> Response:
        form = await _form(request)
        with db() as session:
            try:
                article = session.get(Article, _int(_one(form, "article_id")))
                if article is None:
                    raise FormError("form.error.article")
                order = order_from_form(session, shop, article, form, workshop_day(clock()))
            except FormError as err:
                session.rollback()
                return orders_page(request, session, err, form)
            session.commit()
            return see_other(f"/ordres/{order.id}")

    def order_page(
        request: Request,
        session: Session,
        order: ProductionOrder,
        error: FormError | None = None,
        defect_form: dict[str, list[str]] | None = None,
        rework_form: dict[str, list[str]] | None = None,
        steps_form: dict[str, list[str]] | None = None,
        sent_now: int | None = None,
        defects_noted: bool = False,
        result_noted: int | None = None,
    ) -> Response:
        """`steps_form` : consigne et étapes refusées, remises dans leurs cases. Ce qui vient
        d'être fait se confirme en haut : `sent_now`, envoi reçu par la boutique ;
        `defects_noted`, pièces abîmées ; `result_noted`, résultat d'une retouche."""
        defects = defect_totals(session, order)
        result = session.get(ReworkResult, result_noted) if result_noted is not None else None
        ctx = {
            "order": order,
            "editable": order.status is OrderStatus.DRAFT,
            "closed": order.status in CLOSED_ORDERS,
            "many": many_pieces(sum(line.quantity for line in order.lines)),
            "instructions": order.instructions
            if steps_form is None
            else _one(steps_form, "instructions"),
            "typed_steps": _shown_steps(order.steps)
            if steps_form is None
            else _typed_steps(steps_form),
            "works": [(work, "") for work in work_choices(session, locale)],
            "times": {
                st.id: operation_time(
                    session,
                    st.operation_id,
                    estimated_seconds_per_piece=st.estimated_seconds_per_piece,
                    min_batches=min_batches,
                )
                for st in order.steps
            },
            "min_batches": min_batches,
            "empty_rows": EMPTY_ROWS,
            "error": error,
            "arrived": arrived_shipment(session, sent_now, order),
            "noted": noted_defects(session, order if defects_noted else None),
            "result": result if result is not None and result.order_id == order.id else None,
            "can_ship": order.status in PRODUCING,
            "ready": [
                (_get(session, Variant, v), q) for v, q in ready_to_ship(session, order).items()
            ],
            "defects": [(_get(session, Variant, v).sku, total) for v, total in defects.items()],
            "waiting_rework": [
                (_get(session, Variant, v), total.waiting)
                for v, total in defects.items()
                if total.waiting
            ],
            "reworks": rework_cards(session, order),
            "rework_typed": {name: values[0] for name, values in (rework_form or {}).items()},
            # Saisie refusée : les nombres tapés restent dans leur case.
            "defect_error": defect_form is not None,
            "typed": _typed_defects(defect_form),
            "pending": pending_shipment(session, order),
            "choice": ship_choice(session, order),
            "last_defects": [
                (_get(session, Variant, d.variant_id).sku, d.rework, d.scrap)
                for d in last_defects(session, order) or []
            ],
            "kept": [
                (_get(session, Variant, v).sku, q) for v, q in kept_pieces(session, order).items()
            ],
            "shipments": session.query(Shipment)
            .filter_by(order_id=order.id)
            .order_by(Shipment.id)
            .all(),
        }
        return render(request, "order.html", ctx, 422 if error else 200)

    @app.get("/ordres/{order_id}", response_class=HTMLResponse)
    def show_order(
        request: Request,
        order_id: int,
        envoye: int | None = None,
        abimees: bool = False,
        resultat: int | None = None,
    ) -> Response:
        """Ce qui vient d'être fait depuis cette page : `envoye`, `abimees`, `resultat`."""
        with db() as session:
            return order_page(
                request,
                session,
                _get(session, ProductionOrder, order_id),
                sent_now=envoye,
                defects_noted=abimees,
                result_noted=resultat,
            )

    def save_steps(session: Session, order: ProductionOrder, form: dict[str, list[str]]) -> None:
        try:
            update_order_steps(
                session,
                order,
                _steps(form, chosen_work(session)),
                instructions=_one(form, "instructions"),
                actor=OWNER,
            )
        except FrozenOrderError as exc:
            raise FormError("form.error.frozen") from exc
        except FormError:
            raise
        except ValueError as exc:
            raise FormError("form.error.steps") from exc

    @app.post("/ordres/{order_id}/etapes")
    async def post_order_steps(request: Request, order_id: int) -> Response:
        form = await _form(request)
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                save_steps(session, order, form)
            except FormError as err:
                session.rollback()
                return order_page(request, session, order, err, steps_form=form)
            session.commit()
        return see_other(f"/ordres/{order_id}")

    @app.post("/ordres/{order_id}/urgence")
    async def post_urgency(request: Request, order_id: int) -> Response:
        choice = _one(await _form(request), "urgent")
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                if choice not in {"oui", "non"}:
                    raise ValueError(choice)
                set_urgent(session, order, choice == "oui", actor=OWNER)
                if order.urgent:
                    put_urgent_first(session, workshop_day(clock()), order.id, actor=OWNER)
                session.commit()
            except ValueError:
                session.rollback()
                return order_page(request, session, order, FormError("day.error.urgent"))
        return see_other(f"/ordres/{order_id}")

    @app.post("/ordres/{order_id}/lancer")
    async def post_launch(request: Request, order_id: int) -> Response:
        """Enregistre ce qui est écrit à l'écran, puis lance : tout ou rien."""
        form = await _form(request)
        typed = form if "operation_id" in form else None
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                check_many(sum(line.quantity for line in order.lines), form)
                if typed is not None:
                    save_steps(session, order, typed)
                try:
                    launch_order(session, order, actor=OWNER)
                except ValueError as exc:
                    raise FormError("form.error.launch") from exc
                if order.urgent:
                    put_urgent_first(session, workshop_day(clock()), order.id, actor=OWNER)
            except FormError as err:
                session.rollback()
                return order_page(request, session, order, err, steps_form=typed)
            session.commit()
        return see_other(f"/a-faire?commande={order_id}")

    # Envois vers la boutique (tâche 1.8) ---------------------------------------
    # Envois de tous les ordres (tâche 4.7) : mêmes routes que l'écran de l'ordre, avec
    # `?liste=1` pour revenir ici.
    def shipments_page(
        request: Request,
        session: Session,
        error: FormError | None = None,
        defect_order: int | None = None,
        defect_form: dict[str, list[str]] | None = None,
        sent_now: int | None = None,
        noted_order: int | None = None,
    ) -> Response:
        """`defect_order` : commande dont les pièces abîmées viennent d'être refusées ;
        `sent_now` : envoi que la boutique vient de recevoir ; `noted_order` : commande dont
        les pièces abîmées viennent d'être notées."""
        noted = session.get(ProductionOrder, noted_order) if noted_order is not None else None
        producing = (
            session.query(ProductionOrder)
            .filter(ProductionOrder.status.in_(PRODUCING))
            .order_by(ProductionOrder.urgent.desc(), ProductionOrder.due_date, ProductionOrder.id)
        )
        shipments = session.query(Shipment)
        ctx = {
            "error": error,
            "defect_order": defect_order,
            "arrived": arrived_shipment(session, sent_now),
            "noted": noted_defects(session, noted),
            "typed": _typed_defects(defect_form),
            "pending": shipments.filter_by(status=ShipmentStatus.PENDING)
            .order_by(Shipment.id)
            .all(),
            "ready": [
                (
                    order,
                    [(_get(session, Variant, v), q) for v, q in pieces.items()],
                    ship_choice(session, order),
                )
                for order in producing
                if pending_shipment(session, order) is None
                and (pieces := ready_to_ship(session, order))
            ],
            "sent": shipments.filter_by(status=ShipmentStatus.SENT)
            .order_by(Shipment.id.desc())
            .limit(RECENT_SHIPMENTS)
            .all(),
        }
        return render(request, "shipments.html", ctx, 422 if error else 200)

    @app.get("/envois", response_class=HTMLResponse)
    def show_shipments(
        request: Request, envoye: int | None = None, abimees: int | None = None
    ) -> Response:
        """`envoye` : envoi qui vient de partir ; `abimees` : commande dont la saisie est notée."""
        with db() as session:
            return shipments_page(request, session, sent_now=envoye, noted_order=abimees)

    def send_and_close(
        request: Request,
        session: Session,
        order: ProductionOrder,
        shipment: Shipment,
        from_list: bool,
    ) -> Response:
        """Envoie (ou rejoue) ; en cas d'échec l'envoi reste en attente, progrès gardé."""
        failure = send_and_update(session, shop, shipment, actor=OWNER)
        session.commit()  # lignes déjà passées, trace de l'échec ou ordre mis à jour
        if failure is not None:
            error = FormError(failure[0], **failure[1])
            if from_list:
                return shipments_page(request, session, error)
            return order_page(request, session, order, error)
        page = "/envois" if from_list else f"/ordres/{order.id}"
        return see_other(f"{page}?envoye={shipment.id}")

    @app.post("/ordres/{order_id}/pieces-abimees")
    async def post_defects(request: Request, order_id: int, liste: bool = False) -> Response:
        form = await _form(request)
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                record_defects(session, order, _defects(form), actor=OWNER)
            except (FormError, DefectRefusedError) as err:
                session.rollback()
                if liste:
                    return shipments_page(request, session, FormError(err.key), order_id, form)
                return order_page(request, session, order, FormError(err.key), form)
            session.commit()
        return see_other(
            f"/envois?abimees={order_id}" if liste else f"/ordres/{order_id}?abimees=1"
        )

    @app.post("/ordres/{order_id}/pieces-abimees/annuler")
    def post_cancel_defects(request: Request, order_id: int) -> Response:
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                cancel_last_defects(session, order, actor=OWNER)
            except DefectRefusedError as err:
                session.rollback()
                return order_page(request, session, order, FormError(err.key))
            session.commit()
        return see_other(f"/ordres/{order_id}")

    @app.post("/ordres/{order_id}/retouches")
    async def post_rework(request: Request, order_id: int) -> Response:
        form = await _form(request)
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                create_rework(
                    session,
                    order,
                    _number(form, "variant_id", "rework.error.changed"),
                    quantity=_number(form, "quantity", "rework.error.quantity"),
                    waiting=_number(form, "waiting", "rework.error.changed"),
                    operation_id=_number(form, "operation_id", "rework.error.operation"),
                    estimated_minutes=_number(form, "minutes", "rework.error.minutes"),
                    actor=OWNER,
                )
            except (FormError, ReworkRefusedError) as err:
                session.rollback()
                return order_page(request, session, order, FormError(err.key), rework_form=form)
            session.commit()
        return see_other(f"/ordres/{order_id}#retouches-en-cours")

    @app.post("/ordres/{order_id}/retouches/{card_id}")
    async def post_rework_result(request: Request, order_id: int, card_id: int) -> Response:
        form = await _form(request)
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            card = _get(session, Card, card_id)
            if card.order_id != order.id or card.kind is not CardKind.REWORK:
                raise HTTPException(404)
            try:
                sellable = _number(form, "sellable", "rework.error.result")
                result = record_result(session, card, sellable=sellable, actor=OWNER)
            except (FormError, ReworkRefusedError) as err:
                session.rollback()
                return order_page(request, session, order, FormError(err.key))
            session.commit()
            return see_other(f"/ordres/{order_id}?resultat={result.id}")

    def ship(
        request: Request, order_id: int, liste: bool, choice: ShipmentChoice | None
    ) -> Response:
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            try:
                shipment = validate_shipment(session, order, actor=OWNER, choice=choice)
            except ShipmentRefusedError as err:
                session.rollback()
                if liste:
                    return shipments_page(request, session, FormError(err.key))
                return order_page(request, session, order, FormError(err.key))
            # Identifiant et date de l'envoi enregistrés avant l'appel : un rejeu les réutilise.
            session.commit()
            if shipment is None:  # surplus gardé, rien à envoyer
                return see_other("/envois" if liste else f"/ordres/{order.id}")
            return send_and_close(request, session, order, shipment, liste)

    @app.post("/ordres/{order_id}/envois")
    async def post_shipment(request: Request, order_id: int, liste: bool = False) -> Response:
        choice = choice_of(await _form(request))
        return await run_in_threadpool(ship, request, order_id, liste, choice)

    @app.post("/ordres/{order_id}/envois/{shipment_id}/renvoyer")
    def post_shipment_replay(
        request: Request, order_id: int, shipment_id: int, liste: bool = False
    ) -> Response:
        with db() as session:
            order = _get(session, ProductionOrder, order_id)
            shipment = session.get(Shipment, shipment_id)
            if shipment is None or shipment.order_id != order.id:
                raise HTTPException(404)
            return send_and_close(request, session, order, shipment, liste)

    @app.post("/ordres/{order_id}/envois/{shipment_id}/garder")
    def post_keep_pieces(order_id: int, shipment_id: int, liste: bool = False) -> Response:
        """Garde à l'atelier les pièces que la boutique ne connaît pas (ADR 0064)."""
        with db() as session:
            shipment = session.get(Shipment, shipment_id)
            if shipment is None or shipment.order_id != order_id:
                raise HTTPException(404)
            keep_unknown_pieces(session, shipment, actor=OWNER)
            session.commit()
        return see_other("/envois" if liste else f"/ordres/{order_id}")
