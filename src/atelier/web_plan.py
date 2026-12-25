"""Écrans du plan (tâche 1.6) et des compétences des ouvrières.

Le plan proposé s'affiche seulement s'il a passé la vérification ; un refus n'affiche que
ses raisons. Le plan validé reste affiché et suivi tant que le nouveau n'est pas validé.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.blockages import open_blockages
from atelier.board import without_task
from atelier.config import Settings
from atelier.day import URLS
from atelier.i18n import translate
from atelier.machines import machines, stopped_operations
from atelier.models import Card, Event, Operation, Plan, ProductionOrder, Skill, Worker
from atelier.names import worker_names
from atelier.planning.agent import AgentClient
from atelier.planning.auto import AUTO_ACTOR
from atelier.planning.columns import PlanColumns, build_columns
from atelier.planning.rules import Criterion, RulesError, parse_rules
from atelier.planning.schemas import (
    NO_WISH,
    PlannedCard,
    PlanProposal,
    UnassignedCard,
    Violation,
    Wishes,
)
from atelier.planning.service import (
    PlanRefusedError,
    active_rules,
    already_refused,
    build_snapshot,
    change_assignment,
    change_machine,
    current_plan,
    fill_plan,
    invalidate_plan,
    manual_plan,
    pending_plan,
    plan_as_proposal,
    plan_by_code,
    refuse_and_replan,
    reject_plan,
    reopen_plan,
    set_skills,
    validate_plan,
    was_edited,
    wishes_of,
)
from atelier.planning.stations import competent
from atelier.planning.wishes import why_same, wish_lines
from atelier.web_forms import duration_text, field, read_form, rows
from atelier.web_orders import OWNER


@dataclass(frozen=True)
class ManualEntry:
    """Une ligne du plan à la main : code de l'ouvrière et rang, tels que saisis."""

    worker_code: str
    position: str


NOBODY = "personne"  # colonne « Sans ouvrière »
SHOWN_JOBS = 4  # cartes montrées par ouvrière ; les suivantes sont repliées

# Causes de panne communes au chat et à l'écran Plan (`chat.outage.*`).
OUTAGES = frozenset({"offline", "no_key", "key_refused", "no_credit", "busy", "other"})


def default_agent_client() -> AgentClient:
    """Client réel. Clé : variable du processus, sinon celle du compte Windows (ADR 0033)."""
    import anthropic

    from atelier.config import model_api_key

    key = model_api_key()
    client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    # Sans clé, le SDK crée le client mais l'appel lève une `TypeError` (pas une `APIError`) :
    # on refuse ici le client, l'écran propose alors le plan manuel (démo sans `.env`).
    if not (client.api_key or client.auth_token or getattr(client, "credentials", None)):
        raise RuntimeError("no Anthropic credentials configured")
    return client


def selection(board: PlanColumns, card_id: int | None, names: dict[str, str]) -> dict[str, Any]:
    """La carte choisie : à qui la donner, et si elle peut avancer ou reculer dans sa file."""
    card = next((c for c in board.cards if c.id == card_id and c.can), None)
    column = next((c for c in board.columns if card in c.cards), None)
    ctx: dict[str, Any] = {"selected": card, "holder": column.code if column else None}
    if card is None:
        return ctx
    ctx["givers"] = [(code, names[code]) for code in card.can if code != ctx["holder"]]
    if column is not None:
        rank = column.cards.index(card)
        first = sum(c.in_progress for c in column.cards)  # rien ne passe avant un travail commencé
        ctx["earlier"] = rank - 1 if rank > first else None
        ctx["later"] = rank + 1 if rank + 1 < len(column.cards) else None
    return ctx


def parse_place(value: str) -> tuple[str, int]:
    """« code:rang » ; `ValueError` si le texte est autre chose."""
    code, _, rank = value.rpartition(":")
    position = int(rank)
    if not code or position < 0:
        raise ValueError(value)
    return code, position


def move_of(form: dict[str, list[str]]) -> tuple[str | None, int | None]:
    """Où va la carte : une place précise, une ouvrière (à la fin, ou au rang du glisser), ou
    personne."""
    if "place" in form:
        return parse_place(field(form, "place"))
    to, rank = field(form, "vers"), field(form, "rang")
    if to == NOBODY:
        return None, None
    return parse_place(f"{to}:{rank}") if rank else (parse_place(f"{to}:0")[0], None)


def rules_problems(text: str, locale: str) -> list[str]:
    """Ce qui empêche le code de suivre les règles, une phrase par problème."""

    def named(key: str, criteria: list[Criterion]) -> list[str]:
        names = (translate(locale, f"plan.criterion.{c.value}") for c in criteria)
        return [translate(locale, key, rule=name) for name in names]

    try:
        parse_rules(text)
    except RulesError as err:
        return [
            *(translate(locale, "plan.rules.unknown", rule=line) for line in err.unknown),
            *named("plan.rules.duplicated", err.duplicated),
            *named("plan.rules.missing", err.missing),
        ]
    return []


def wish_of(form: dict[str, list[str]]) -> Wishes:
    """Ce qu'elle a cliqué sur l'écran du refus ; `ValueError` : numéro de commande illisible."""
    order, worker = field(form, "commande"), field(form, "ouvriere")
    return Wishes(
        first_orders=[int(order)] if order else [],
        spared_workers=[worker] if worker else [],
        same_worker=bool(field(form, "meme_ouvriere")),
    )


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    templates.env.filters["duration"] = duration_text
    templates.env.globals["violation_key"] = lambda v: (
        f"plan.violation.{v['code'] if isinstance(v, dict) else v.code}"
    )
    templates.env.globals["plan_error_key"] = lambda e: (
        f"chat.outage.{e}" if e in OUTAGES else f"plan.error.{e}"
    )
    # Refus d'un plan : un code inconnu, tapé dans le formulaire, reste montré tel quel.
    templates.env.filters["worker_name"] = lambda code, names: names.get(code, code)
    min_batches = settings.median_min_batches

    def render(request: Request, name: str, ctx: dict[str, Any], status: int = 200) -> Response:
        return templates.TemplateResponse(request, name, ctx, status_code=status)

    # Compétences -------------------------------------------------------------
    def skills_page(
        request: Request, session: Session, worker: Worker, error: str | None = None
    ) -> Response:
        ctx = {
            "worker": worker,
            "name": worker_names(session)[worker.code],
            "operations": session.query(Operation).order_by(Operation.code).all(),
            "skills": {s.operation_id for s in session.query(Skill).filter_by(worker_id=worker.id)},
            "error": error,
        }
        return render(request, "skills.html", ctx, 422 if error else 200)

    def _worker(session: Session, worker_id: int) -> Worker:
        worker = session.get(Worker, worker_id)
        if worker is None:
            raise HTTPException(404)
        return worker

    @app.get("/ouvrieres/{worker_id}/competences", response_class=HTMLResponse)
    def show_skills(request: Request, worker_id: int) -> Response:
        with factory() as session:
            return skills_page(request, session, _worker(session, worker_id))

    @app.post("/ouvrieres/{worker_id}/competences")
    async def post_skills(request: Request, worker_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            worker = _worker(session, worker_id)
            try:
                ids = {int(x) for x in form.get("operation_id", [])}
                set_skills(
                    session, worker, ids, can_cut=field(form, "can_cut") == "on", actor=OWNER
                )
                session.commit()
            except ValueError:
                session.rollback()
                return skills_page(request, session, worker, "skills.error")
        return RedirectResponse("/ouvrieres", status_code=303)

    # Plan ---------------------------------------------------------------------------
    # Mêmes routes pour l'écran Plan et pour la démarche guidée (ADR 0031) : `?journee=1`
    # choisit seulement l'écran affiché ensuite.
    def guided(request: Request) -> bool:
        return request.url.path == URLS["plan"] or request.query_params.get("journee") == "1"

    def back(request: Request, suffix: str = "") -> Response:
        url = URLS["plan"] if guided(request) else "/plan"
        return RedirectResponse(url + suffix, status_code=303)

    def guide_ctx(request: Request) -> dict[str, Any]:
        return {"guided": guided(request), "query": "?journee=1" if guided(request) else ""}

    def plan_page(
        request: Request,
        session: Session,
        *,
        refusal: list[Violation] | None = None,
        error: str | None = None,
        change_refused: bool = False,
        urgent_order: ProductionOrder | None = None,
        urgent_planned: bool = False,
        card_id: int | None = None,
    ) -> Response:
        """`card_id` : carte choisie d'un clic, à donner à une ouvrière."""
        current, pending = current_plan(session), pending_plan(session)
        workers = worker_names(session)
        snapshot = build_snapshot(session, clock(), min_batches=min_batches)
        idle = frozenset(w.code for w in without_task(session, clock()))

        def columns(plan: Plan | None) -> PlanColumns | None:
            if plan is None:
                return None
            ids = [a.card_id for a in plan.assignments] + [u["card_id"] for u in plan.unassigned]
            cards = {c.id: c for c in session.query(Card).filter(Card.id.in_(ids))}
            return build_columns(
                plan,
                cards,
                workers,
                snapshot,
                followed=current if plan is pending else None,
                editable=plan is pending,
                idle=idle if plan is current else frozenset(),
                names={m.id: m.name for m in machines(session)},
            )

        board = columns(pending or current)
        proposed_by = (
            session.query(Event.actor)
            .filter_by(kind="plan.proposed", entity="plan", entity_id=pending.id)
            .scalar()
            if pending
            else None
        )
        rules = active_rules(session, actor=OWNER)
        wishes = wishes_of(session, pending) if pending else NO_WISH
        same = pending is not None and already_refused(session, pending)

        named = workers.__getitem__
        ctx = {
            # Refus du plan précédent (ADR 0050) : ce qui est suivi, ou pourquoi rien ne change.
            "wishes": wish_lines(wishes, named, settings.locale),
            "same_plan": why_same(wishes, named, settings.locale) if same else None,
            # Plan demandé par la tâche de fond après une sortie sans retour (tâche 2.2).
            "auto_minutes": settings.exit_replan_minutes if proposed_by == AUTO_ACTOR else None,
            "rules": rules,
            "rules_problems": rules_problems(rules.text, settings.locale),
            "board": board,
            "followed": current is not None,
            "followed_board": columns(current) if pending else None,
            "worker_names": workers,
            "shown_jobs": SHOWN_JOBS,
            **(selection(board, card_id, workers) if board and pending else {}),
            "blockages": open_blockages(session),
            "broken": stopped_operations(session),
            "operation_names": {o.id: o.name for o in session.query(Operation)},
            "pending": pending,
            "refusal": refusal or [],
            "change_refused": change_refused,
            "urgent_order": urgent_order,
            "urgent_planned": urgent_planned,
            "error": error,
            **guide_ctx(request),
        }
        session.commit()  # règles par défaut enregistrées au premier affichage
        status = 422 if (refusal or error) else 200
        return render(request, "plan.html", ctx, status)

    @app.get("/plan", response_class=HTMLResponse)
    @app.get(URLS["plan"], response_class=HTMLResponse)
    def show_plan(
        request: Request,
        refus: int | None = None,
        erreur: str | None = None,
        urgente: int | None = None,
        propose: int | None = None,
        carte: int | None = None,
    ) -> Response:
        """`urgente` : commande notée urgente juste avant ; `propose` : plan préparé pour elle."""
        with factory() as session:
            refusal: list[Violation] = []
            if refus is not None:
                event = session.get(Event, refus)
                if event is not None and event.kind == "plan.decision":
                    refusal = [Violation.model_validate(v) for v in event.payload["violations"]]
            known = OUTAGES | {
                "unavailable",
                "refusal",
                "max_steps",
                "max_tokens",
                "unreadable",
                "concurrent",
                "rules",
            }
            order = session.get(ProductionOrder, urgente) if urgente is not None else None
            pending = pending_plan(session)
            return plan_page(
                request,
                session,
                refusal=refusal,
                error=erreur if erreur in known else None,
                urgent_order=order if order is not None and order.urgent else None,
                urgent_planned=pending is not None and pending.id == propose,
                card_id=carte,
            )

    @app.post("/plan/proposer")
    def post_propose(request: Request) -> Response:
        with factory() as session:
            try:
                decision = plan_by_code(
                    session,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except IntegrityError:
                session.rollback()
                return back(request, "?erreur=concurrent")
        if decision.error:
            return back(request, f"?erreur={decision.error}")
        if decision.plan is None:
            return back(request, f"?refus={decision.event_id}")
        return back(request)

    def _pending(session: Session, plan_id: int) -> Plan:
        plan = session.get(Plan, plan_id)
        if plan is None or plan is not pending_plan(session):
            raise HTTPException(404)
        return plan

    @app.post("/plan/{plan_id}/valider")
    def post_validate(request: Request, plan_id: int) -> Response:
        with factory() as session:
            plan = _pending(session, plan_id)
            try:
                validate_plan(session, plan, at=clock(), min_batches=min_batches, actor=OWNER)
                session.commit()
            except PlanRefusedError as err:
                # L'atelier a bougé depuis la proposition : le plan n'est plus affiché.
                session.rollback()
                invalidate_plan(session, plan, err.violations, actor=OWNER)
                session.commit()
                return plan_page(request, session, refusal=err.violations)
        return back(request)

    @app.get("/plan/{plan_id}/refuser", response_class=HTMLResponse)
    def ask_why(request: Request, plan_id: int, motif: str | None = None) -> Response:
        """« Qu'est-ce qui ne va pas ? » : sans réponse, le code referait le même plan (ADR 0050).
        Rien n'est refusé avant le choix."""
        with factory() as session:
            plan = pending_plan(session)
            if plan is None or plan.id != plan_id:
                return back(request)
            snapshot = build_snapshot(session, clock(), min_batches=min_batches)
            wishes = wishes_of(session, plan)
            # Seul un travail à commencer, que quelqu'un de présent sait faire, peut changer.
            todo = {c.id: c for c in snapshot.cards if c.status == "todo"}
            given = [a.card_id for a in plan.assignments]
            given += [
                u["card_id"]
                for u in plan.unassigned
                if u.get("held") and u["card_id"] in todo
                if not snapshot.set_aside(todo[u["card_id"]])
            ]
            free = [todo[card_id] for card_id in given if card_id in todo]
            ids = {c.order_id for c in free}
            orders = (
                session.query(ProductionOrder)
                .filter(ProductionOrder.id.in_(ids - set(wishes.first_orders[:1])))
                .order_by(ProductionOrder.due_date, ProductionOrder.id)
                .all()
            )
            here = {w.code for w in snapshot.workers if w.present} - set(wishes.spared_workers)
            names = worker_names(session)
            loaded = {a.worker.code for a in plan.assignments if a.card_id in todo}
            ctx = {
                "plan_id": plan.id,
                "motive": motif if motif in {"commande", "ouvriere"} else None,
                "orders": orders if len(ids) > 1 else [],
                "stuck": not free,
                "workers": [(c, names[c]) for c in sorted(loaded & here)],
                "same_worker": not wishes.same_worker and any(c.kind == "batch" for c in free),
                "edited": was_edited(session, plan),
                "home": URLS["plan"] if guided(request) else "/plan",
                **guide_ctx(request),
            }
            return render(request, "plan_refuse.html", ctx)

    @app.post("/plan/{plan_id}/refuser")
    async def post_reject(request: Request, plan_id: int) -> Response:
        """Avec une demande, un nouveau plan qui la suit ; sans demande, seulement le refus."""
        form = await read_form(request)
        with factory() as session:
            plan = _pending(session, plan_id)
            try:
                wish = wish_of(form)
                if wish == NO_WISH:
                    reject_plan(session, plan, actor=OWNER)
                    session.commit()
                    return back(request)
                decision = refuse_and_replan(
                    session,
                    plan,
                    wish,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except IntegrityError:
                session.rollback()
                return back(request, "?erreur=concurrent")
            except ValueError:
                session.rollback()
                return plan_page(request, session, error="unreadable")
        if decision.error:
            return back(request, f"?erreur={decision.error}")
        if decision.plan is None:
            return back(request, f"?refus={decision.event_id}")
        return back(request)

    @app.post("/plan/changer")
    def post_reopen(request: Request) -> Response:
        with factory() as session:
            try:
                reopen_plan(
                    session,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except LookupError as exc:
                raise HTTPException(404) from exc
            except PlanRefusedError as err:
                session.rollback()
                return plan_page(request, session, refusal=err.violations)
            except IntegrityError:
                session.rollback()
                return back(request, "?erreur=concurrent")
        return back(request)

    @app.post("/plan/{plan_id}/repartir")
    def post_fill(request: Request, plan_id: int) -> Response:
        with factory() as session:
            plan = _pending(session, plan_id)
            try:
                fill_plan(
                    session,
                    plan,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except PlanRefusedError as err:
                session.rollback()
                return plan_page(request, session, refusal=err.violations, change_refused=True)
            except RulesError:
                session.rollback()
                return back(request, "?erreur=rules")
        return back(request)

    @app.post("/plan/{plan_id}/affectation")
    async def post_assignment(request: Request, plan_id: int) -> Response:
        form = await read_form(request)
        with factory() as session:
            plan = _pending(session, plan_id)
            try:
                card_id = int(field(form, "card_id"))
                worker_code, position = move_of(form)
                change_assignment(
                    session,
                    plan,
                    card_id,
                    worker_code,
                    position,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except PlanRefusedError as err:
                session.rollback()
                return plan_page(request, session, refusal=err.violations, change_refused=True)
            except ValueError:
                session.rollback()
                return plan_page(request, session, error="unreadable")
        # Retour sur la carte changée : le clavier et le regard restent au même endroit.
        return back(request, f"#carte-{card_id}")

    @app.post("/plan/{plan_id}/machine")
    async def post_machine(request: Request, plan_id: int) -> Response:
        """Machine d'aujourd'hui (ADR 0060) ; l'habitude se note à l'écran « Machines »."""
        form = await read_form(request)
        with factory() as session:
            plan = _pending(session, plan_id)
            try:
                change_machine(
                    session,
                    plan,
                    int(field(form, "machine")),
                    field(form, "vers"),
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                session.commit()
            except PlanRefusedError as err:
                session.rollback()
                return plan_page(request, session, refusal=err.violations, change_refused=True)
            except ValueError:
                session.rollback()
                return plan_page(request, session, error="machine")
        return back(request, "#machines-du-jour")

    # Repli manuel -----------------------------------------------------------------------
    def manual_page(
        request: Request,
        session: Session,
        refusal: list[Violation] | None = None,
        error: str | None = None,
        typed: dict[int, ManualEntry] | None = None,
    ) -> Response:
        """`typed` : la saisie refusée, montrée telle quelle pour être corrigée."""
        snapshot = build_snapshot(session, clock(), min_batches=min_batches)
        base = pending_plan(session) or current_plan(session)
        prefill: dict[int, ManualEntry] = {
            a.card_id: ManualEntry(a.worker_code, str(a.position))
            for a in (plan_as_proposal(base).assignments if base else [])
        }
        if typed is not None:
            prefill = typed
        present = [w for w in snapshot.workers if w.present]
        who_can = {
            card.id: [w.code for w in present if competent(w, card)] for card in snapshot.cards
        }
        orders = {o.id: o for o in session.query(ProductionOrder)}
        operations = {op.code: op.name for op in session.query(Operation)}
        ctx = {
            "cards": snapshot.cards,
            "workers": present,
            "who_can": who_can,
            "articles": {c.id: orders[c.order_id].article.name for c in snapshot.cards},
            "operation_names": operations,
            "prefill": prefill,
            "worker_names": worker_names(session),
            **guide_ctx(request),
            "refusal": refusal or [],
            "error": error,
        }
        return render(request, "plan_manual.html", ctx, 422 if (refusal or error) else 200)

    @app.get("/plan/manuel", response_class=HTMLResponse)
    def show_manual(request: Request) -> Response:
        with factory() as session:
            return manual_page(request, session)

    @app.post("/plan/manuel")
    async def post_manual(request: Request) -> Response:
        form = await read_form(request)
        typed: dict[int, ManualEntry] = {}
        with factory() as session:
            try:
                planned: list[PlannedCard] = []
                unassigned: list[UnassignedCard] = []
                blank: list[tuple[int, str]] = []
                snapshot = build_snapshot(session, clock(), min_batches=min_batches)
                aside = {c.id for c in snapshot.cards if snapshot.set_aside(c)}
                for card, worker_code, position in rows(form, "card_id", "worker_code", "position"):
                    if card.strip().isdigit():
                        typed[int(card)] = ManualEntry(worker_code.strip(), position.strip())
                    code = worker_code.strip()
                    if not code:
                        unassigned.append(
                            UnassignedCard(
                                card_id=int(card),
                                reason="plan manuel : sans ouvrière",
                                held=int(card) in aside,
                            )
                        )
                    elif position.strip():
                        rank = int(position)
                        planned.append(
                            PlannedCard(card_id=int(card), worker_code=code, position=rank)
                        )
                    else:
                        blank.append((int(card), code))
                # Rang vide : après la dernière carte de l'ouvrière, rangs tapés compris, puis dans
                # l'ordre du formulaire. Sinon il pouvait prendre le rang d'une carte déjà là.
                next_position: dict[str, int] = {}
                for a in planned:
                    next_position[a.worker_code] = max(
                        next_position.get(a.worker_code, 0), a.position + 1
                    )
                for card_id, code in blank:
                    rank = next_position.get(code, 0)
                    next_position[code] = rank + 1
                    planned.append(PlannedCard(card_id=card_id, worker_code=code, position=rank))
                manual_plan(
                    session,
                    PlanProposal(assignments=planned, unassigned=unassigned),
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                )
                session.commit()
            except PlanRefusedError as err:
                session.rollback()
                return manual_page(request, session, err.violations, typed=typed)
            except IntegrityError:
                session.rollback()
                return manual_page(request, session, error="concurrent")
            except ValueError:
                session.rollback()
                return manual_page(request, session, error="unreadable", typed=typed)
        return back(request)
