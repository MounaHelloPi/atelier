"""Chat de la propriétaire (tâche 3.4, ADR 0025) : envoi, nouvel essai, cartes.

Avec htmx, la réponse est le seul bloc `#chat` ; sans JavaScript, la page entière. L'appel au
modèle se fait hors transaction et hors de la boucle asynchrone : les pointages restent libres.
"""

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atelier.chat.agent import ChatTurn, run_chat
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
    screen_of,
    unanswered,
)
from atelier.chat.tools import CardRefusedError, ChatToolbox
from atelier.config import Settings
from atelier.models import ChatCard
from atelier.planning.agent import AgentClient
from atelier.shop import ShopGateway
from atelier.web_forms import field, read_form
from atelier.web_orders import OWNER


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

    def chat_view() -> ChatView:
        with factory() as session:
            return build_chat(session)

    def chat_outage() -> str | None:
        with factory() as session:
            return current_outage(session)

    # Appelées par les gabarits : le chat est sur tous les écrans de la propriétaire.
    templates.env.globals["chat_view"] = chat_view
    templates.env.globals["chat_outage"] = chat_outage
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
            return RedirectResponse(f"{screen}#chat", status_code=303)
        ctx = {
            "chat_screen": screen,
            "chat_error": (error.key, getattr(error, "params", {})) if error else None,
            "chat_text": text,
            "chat_focus": True,
        }
        name = "_chat.html" if htmx else "chat.html"
        headers = {"HX-Refresh": "true"} if htmx and refresh else None
        return templates.TemplateResponse(request, name, ctx, status_code=status, headers=headers)

    def answer(message_id: int) -> None:
        at = clock()
        with factory() as session:
            message = unanswered(session)
            if message is None or message.id != message_id:
                return
            messages = conversation(session, message, at=at, locale=settings.locale)
        toolbox = ChatToolbox(
            factory,
            shop,
            at=at,
            min_batches=settings.median_min_batches,
            locale=settings.locale,
        )
        try:
            client = agent_client()
        except Exception:  # client impossible à créer : aucune clé configurée
            turn = ChatTurn(outage="no_key", transcript=messages)
        else:
            turn = run_chat(client, toolbox, messages, model=model, max_steps=max_steps)
        with factory() as session:
            try:
                record_turn(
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
        await run_in_threadpool(answer, message.id)
        return reply(request, screen)

    @app.post("/chat/reessayer")
    async def post_retry(request: Request) -> Response:
        screen = screen_of(field(await read_form(request), "screen"))
        with factory() as session:
            message = unanswered(session)
        if message is not None:
            await run_in_threadpool(answer, message.id)
        return reply(request, screen)

    def _card(session: Session, card_id: int) -> ChatCard:
        card = session.get(ChatCard, card_id)
        if card is None:
            raise HTTPException(404)
        return card

    def confirm(card_id: int) -> tuple[bool, CardRefusedError | None]:
        """Vrai : enregistré. Une erreur n'est renvoyée que si la carte attend toujours."""
        with factory() as session:
            card = _card(session, card_id)
            try:
                done = confirm_card(session, shop, card, at=clock(), actor=OWNER)
                if done:
                    session.commit()
                else:
                    session.rollback()
                return done, None
            except CardRefusedError as err:
                session.rollback()
                if err.transient:
                    return False, err
                invalidate_card(session, card, err, at=clock(), actor=OWNER)
                session.commit()
                return False, None
            except IntegrityError:  # même référence créée au même moment par un autre écran
                session.rollback()
                return False, CardRefusedError("chat.card.error.retry", transient=True)

    @app.post("/chat/cartes/{card_id}/confirmer")
    async def post_confirm(request: Request, card_id: int) -> Response:
        screen = screen_of(field(await read_form(request), "screen"))
        done, error = await run_in_threadpool(confirm, card_id)
        # La page montre l'ordre changé ; ailleurs, un formulaire en cours de saisie est gardé.
        refresh = done and (screen == "/" or screen.startswith("/ordres"))
        return reply(request, screen, error=error, refresh=refresh)

    @app.post("/chat/cartes/{card_id}/refuser")
    async def post_refuse(request: Request, card_id: int) -> Response:
        screen = screen_of(field(await read_form(request), "screen"))
        with factory() as session:
            refuse_card(session, _card(session, card_id), at=clock(), actor=OWNER)
            session.commit()
        return reply(request, screen)
