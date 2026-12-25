"""Chat de la propriétaire (tâches 3.4 et 3.5, ADR 0025) : envoi, nouvel essai, cartes, plan.

Avec htmx, la réponse est le seul bloc `#chat` ; sans JavaScript, la page entière. L'appel au
modèle se fait hors transaction et hors de la boucle asynchrone : les pointages restent libres.
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse, Response, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.chat.agent import CHAT_TOOLS, ChatTurn, run_chat
from atelier.chat.changes import StaleChangesError
from atelier.chat.live import LiveAnswer
from atelier.chat.meter import (
    LiveMeter,
    Meter,
    PastTurn,
    last_meter,
    meter_history,
    meter_on,
    today_total,
)
from atelier.chat.plans import plan_without_agent, post_decision, post_error, refuse_without_agent
from atelier.chat.service import (
    MAX_TEXT,
    ChatError,
    ChatView,
    add_message,
    build_chat,
    confirm_card,
    conversation,
    current_outage,
    invalidate_card,
    record_turn,
    refuse_card,
    renew_changes,
    screen_of,
    unanswered,
    undo_card,
)
from atelier.chat.tools import CardRefusedError, ChatToolbox, PlanRefusal, PlanRequest
from atelier.clock import to_local
from atelier.config import Settings
from atelier.models import ChatCard, ChatCardKind, ProductionOrder, Shipment
from atelier.planning.agent import AgentClient
from atelier.shipments import ShipmentChoice, pending_shipment, send_and_update
from atelier.shop import ShopGateway
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER, choice_of

# Écrans rechargés quand le plan change : ils le montrent.
ASSISTANT = "/assistant"
TOOL_NAMES = {tool["name"] for tool in CHAT_TOOLS}
PLAN_SCREENS = {"/", "/plan", "/journee/plan"}


def dollars(amount: float) -> str:
    """Au millième : une demande coûte souvent moins d'un centime."""
    if 0 < amount < 0.001:
        return "moins de 0,001\u00a0$"
    return f"{amount:.3f}\u00a0$".replace(".", ",")


def shows_workshop(screen: str) -> bool:
    """L'écran montre ce qu'une carte change : il est rechargé, sauf un formulaire en cours."""
    return screen in PLAN_SCREENS | {"/journee/equipe", "/journee/commandes"} or (
        screen.startswith(("/ordres", "/ouvrieres")) and not screen.startswith("/ordres/nouveau")
    )


def register(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: Settings,
    clock: Callable[[], datetime],
    agent_client: Callable[[], AgentClient],
    shop: ShopGateway,
) -> None:
    factory: Callable[[], Session] = app.state.session_factory
    model, max_steps = settings.agent_model, settings.agent_max_steps
    min_batches = settings.median_min_batches

    def chat_view() -> ChatView:
        with factory() as session:
            return build_chat(session)

    def chat_outage() -> str | None:
        with factory() as session:
            return current_outage(session)

    live = LiveMeter()
    writing = LiveAnswer()

    def chat_meter() -> Meter | None:
        with factory() as session:
            if not meter_on(session):
                return None
            return live.now or last_meter(session, clock())

    def chat_meter_history() -> list[PastTurn]:
        with factory() as session:
            return meter_history(session) if meter_on(session) else []

    # Appelées par les gabarits : le chat est sur tous les écrans de la propriétaire.
    templates.env.globals["chat_view"] = chat_view
    templates.env.globals["chat_outage"] = chat_outage
    templates.env.globals["chat_meter"] = chat_meter
    templates.env.globals["chat_meter_history"] = chat_meter_history
    # Un nom d'outil inventé par le modèle est montré tel quel, sous un libellé général.
    templates.env.globals["tool_key"] = lambda name: (
        f"meter.tool.{name if name in TOOL_NAMES else 'other'}"
    )
    # Milliers séparés par une espace fine insécable.
    templates.env.filters["hour"] = lambda at: to_local(at).strftime("%H:%M")
    templates.env.filters["thousands"] = lambda n: f"{n:,}".replace(",", "\u202f")
    templates.env.filters["dollars"] = dollars
    templates.env.globals["chat_max_text"] = MAX_TEXT
    templates.env.globals["screen_of"] = screen_of
    templates.env.globals["chat_key"] = lambda part, value: f"chat.{part}.{value}"

    def reply(
        request: Request,
        screen: str,
        *,
        error: CardRefusedError | ChatError | None = None,
        text: str = "",
        status: int = 200,
        refresh: bool = False,
    ) -> Response:
        htmx = request.headers.get("HX-Request") == "true"
        if not htmx and error is None:
            # L'accueil n'a pas de conversation : elle s'ouvre sur l'écran de l'assistant.
            shown = ASSISTANT if screen == "/" else screen
            return RedirectResponse(f"{shown}#chat", status_code=303)
        ctx = {
            "chat_screen": screen,
            "chat_error": (error.key, getattr(error, "params", {})) if error else None,
            "chat_text": text,
            "chat_focus": True,
            "chat_oob": htmx,
        }
        name = "_chat.html" if htmx else "chat.html"
        headers = {"HX-Refresh": "true"} if htmx and refresh else None
        return templates.TemplateResponse(request, name, ctx, status_code=status, headers=headers)

    def code_plan(session: Session, request: PlanRequest | PlanRefusal) -> bool:
        at, locale = clock(), settings.locale
        try:
            if isinstance(request, PlanRefusal):
                refuse_without_agent(
                    session, request, at=at, min_batches=min_batches, actor=OWNER, locale=locale
                )
            else:
                plan_without_agent(
                    session, at=at, min_batches=min_batches, actor=OWNER, locale=locale
                )
            session.commit()
        except IntegrityError:  # un autre plan vient d'être enregistré
            session.rollback()
            post_error(session, "concurrent", at=clock(), locale=settings.locale)
            session.commit()
        return True

    def answer(message_id: int) -> bool:
        """Vrai : un plan a été demandé, les écrans qui le montrent ont changé."""
        at = clock()
        with factory() as session:
            message = unanswered(session)
            if message is None or message.id != message_id:
                return False
            messages = conversation(session, message, at=at, locale=settings.locale)
            show = live.start(today_total(session, at), model)
        writing.start()
        toolbox = ChatToolbox(
            factory,
            shop,
            at=at,
            min_batches=min_batches,
            locale=settings.locale,
            batch_size=settings.default_batch_size,
        )
        try:
            client = agent_client()
        except Exception:  # client impossible à créer : aucune clé configurée
            turn = ChatTurn(outage="no_key", transcript=messages)
        else:
            turn = run_chat(
                client,
                toolbox,
                messages,
                model=model,
                max_steps=max_steps,
                on_step=show,
                on_text=writing.show,
            )
        finally:
            live.stop()
            writing.stop()
        with factory() as session:
            try:
                recorded = record_turn(
                    session,
                    message_id,
                    turn,
                    toolbox.draft,
                    at=clock(),
                    model=model,
                    max_steps=max_steps,
                )
                session.commit()
            except IntegrityError:  # une autre réponse au même message vient d'être enregistrée
                session.rollback()
                return False
            if not recorded or toolbox.plan_request is None:
                return False
            return code_plan(session, toolbox.plan_request)

    @app.get(ASSISTANT, response_class=HTMLResponse)
    def show_assistant(request: Request) -> Response:
        return templates.TemplateResponse(request, "assistant.html", {})

    @app.get("/assistant/compteur", response_class=HTMLResponse)
    def show_meter(request: Request) -> Response:
        """Le seul compteur, relu chaque seconde pendant une réponse (`atelier.js`)."""
        return templates.TemplateResponse(request, "_chat_meter.html", {})

    @app.get("/assistant/direct")
    async def follow_answer() -> StreamingResponse:
        """La réponse en train de s'écrire (`atelier.js`). Rien n'est enregistré ici : la réponse
        du POST remplace ce texte par celui du journal, avec sa carte."""
        return StreamingResponse(
            writing.follow(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.post("/chat")
    async def post_message(request: Request) -> Response:
        form = await read_form(request)
        screen, text = screen_of(field(form, "screen")), field(form, "text")
        with factory() as session:
            try:
                message = add_message(session, text, screen=screen, at=clock(), actor=OWNER)
                session.commit()
            except ChatError as err:
                session.rollback()
                return reply(request, screen, error=err, text=text, status=422)
        planned = await run_in_threadpool(answer, message.id)
        return reply(request, screen, refresh=planned and screen in PLAN_SCREENS)

    @app.post("/chat/reessayer")
    async def post_retry(request: Request) -> Response:
        screen = screen_of(field(await read_form(request), "screen"))
        with factory() as session:
            message = unanswered(session)
        planned = message is not None and await run_in_threadpool(answer, message.id)
        return reply(request, screen, refresh=planned and screen in PLAN_SCREENS)

    def _card(session: Session, card_id: int) -> ChatCard:
        card = session.get(ChatCard, card_id)
        if card is None:
            raise HTTPException(404)
        return card

    def refused(
        session: Session, card: ChatCard, err: CardRefusedError
    ) -> tuple[bool, CardRefusedError | None]:
        session.rollback()
        if err.transient:
            return False, err
        invalidate_card(session, card, err, at=clock(), actor=OWNER)
        session.commit()
        return False, None

    def confirm(
        card_id: int, choice: ShipmentChoice | None = None
    ) -> tuple[bool, CardRefusedError | None]:
        """Vrai : enregistré. Une erreur n'est renvoyée que si la carte attend toujours."""
        with factory() as session:
            card = _card(session, card_id)
            try:
                done = confirm_card(
                    session,
                    shop,
                    card,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    choice=choice,
                    locale=settings.locale,
                )
                if not done:
                    session.rollback()
                    return False, None
                shipment_id = None
                if card.kind is ChatCardKind.SHIPMENT:
                    order = session.get_one(ProductionOrder, card.order_id)
                    pending = pending_shipment(session, order)
                    shipment_id = pending.id if pending else None
                session.commit()
            except StaleChangesError:
                session.rollback()
                try:
                    renew_changes(
                        session,
                        shop,
                        card,
                        at=clock(),
                        min_batches=min_batches,
                        locale=settings.locale,
                    )
                    session.commit()
                    return False, None
                except CardRefusedError as err:
                    return refused(session, card, err)
            except CardRefusedError as err:
                return refused(session, card, err)
            except IntegrityError:  # même référence créée au même moment par un autre écran
                session.rollback()
                return False, CardRefusedError("chat.card.error.retry", transient=True)
        if shipment_id is not None:
            # Identifiant et date de l'envoi enregistrés avant l'appel : un rejeu les réutilise,
            # comme depuis l'écran de l'ordre.
            with factory() as session:
                shipment = session.get_one(Shipment, shipment_id)
                failure = send_and_update(session, shop, shipment, actor=OWNER)
                session.commit()
            if failure is not None:
                return True, CardRefusedError(failure[0], transient=True, **failure[1])
        return True, None

    @app.post("/chat/cartes/{card_id}/confirmer")
    async def post_confirm(request: Request, card_id: int) -> Response:
        form = await read_form(request)
        screen = screen_of(field(form, "screen"))
        done, error = await run_in_threadpool(confirm, card_id, choice_of(form))
        # La page montre ce qui a changé ; ailleurs, un formulaire en cours de saisie est gardé.
        return reply(request, screen, error=error, refresh=done and shows_workshop(screen))

    def undo(card_id: int) -> tuple[bool, CardRefusedError | None]:
        with factory() as session:
            card = _card(session, card_id)
            try:
                done, decision = undo_card(
                    session,
                    card,
                    at=clock(),
                    min_batches=min_batches,
                    actor=OWNER,
                    locale=settings.locale,
                )
                if decision is not None:
                    post_decision(session, decision, at=clock(), locale=settings.locale)
                session.commit()
            except CardRefusedError as err:
                session.rollback()
                return False, err
            except IntegrityError:
                session.rollback()
                return False, CardRefusedError("chat.card.error.retry", transient=True)
        return done, None

    @app.post("/chat/cartes/{card_id}/annuler")
    async def post_undo(request: Request, card_id: int) -> Response:
        screen = screen_of(field(await read_form(request), "screen"))
        done, error = await run_in_threadpool(undo, card_id)
        return reply(request, screen, error=error, refresh=done and shows_workshop(screen))

    @app.post("/chat/cartes/{card_id}/refuser")
    async def post_refuse(request: Request, card_id: int) -> Response:
        screen = screen_of(field(await read_form(request), "screen"))
        with factory() as session:
            card = _card(session, card_id)
            refused = refuse_card(session, card, at=clock(), actor=OWNER)
            plan_refused = refused and card.kind is ChatCardKind.PLAN
            session.commit()
        return reply(request, screen, refresh=plan_refused and screen in PLAN_SCREENS)
