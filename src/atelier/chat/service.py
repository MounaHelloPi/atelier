"""Conversation gardée en base et cartes de confirmation (ADR 0025).

Un message suit trois temps, comme le plan : enregistré dans une transaction courte, envoyé au
modèle hors transaction, puis réponse et trace dans une autre transaction courte.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from atelier.chat.agent import ChatTurn
from atelier.chat.tools import (
    DRAFTS,
    CardRefusedError,
    Draft,
    LaunchDraft,
    OrderDraft,
    kind_of,
    launch_request,
    order_errors,
    order_request,
)
from atelier.clock import to_local, workshop_day
from atelier.events import record_event
from atelier.i18n import translate
from atelier.models import (
    Article,
    ChatAuthor,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    ChatMessage,
    ProductionOrder,
)
from atelier.names import contains_worker_name
from atelier.orders import create_order, launch_order
from atelier.shop import ShopGateway

MAX_TEXT = 2000
HISTORY = 20  # messages envoyés au modèle : borne le coût d'un message (ADR 0025)
SHOWN = 30  # messages affichés

# Écrans de la propriétaire, du plus précis au plus général : seule destination possible après un
# envoi, et seule information d'écran donnée à l'agent.
_SCREENS = [
    r"/ordres/\d+/coupe",
    r"/ordres/\d+",
    r"/articles/\d+/fiche",
    r"/imprevus/\d+",
    r"/plan/manuel",
    r"/(?:ordres|plan|imprevus|blocages|ouvrieres|articles|operations)",
]
_SCREEN_KEYS = {
    "ordres": "nav.orders",
    "plan": "nav.plan",
    "imprevus": "nav.incidents",
    "blocages": "nav.blockages",
    "ouvrieres": "nav.workers",
    "articles": "nav.articles",
    "operations": "nav.operations",
}


class ChatError(ValueError):
    """Message refusé avant tout envoi ; `key` est la clé du message dans le catalogue."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def screen_of(path: str) -> str:
    for pattern in _SCREENS:
        if found := re.match(rf"{pattern}(?=/|$)", path):
            return found.group(0)
    return "/"


def _describe_screen(screen: str, locale: str) -> str:
    parts = screen.strip("/").split("/")
    number = parts[1] if len(parts) > 1 and parts[1].isdigit() else None
    if parts[0] == "ordres" and number:
        page = "coupe et lots de l'ordre" if parts[-1] == "coupe" else "ordre"
        return f"{page} n° {number}"
    if parts[0] == "articles" and number:
        return f"fiche technique de l'article n° {number}"
    if parts[0] == "imprevus" and number:
        return f"imprévu n° {number}"
    key = _SCREEN_KEYS.get(parts[0])
    return translate(locale, key) if key else "accueil"


# Messages ---------------------------------------------------------------------------------
def add_message(
    session: Session, text: str, *, screen: str, at: datetime, actor: str
) -> ChatMessage:
    """Refus avant tout envoi et sans rien enregistrer (ADR 0022)."""
    text = text.strip()
    if not text:
        raise ChatError("chat.error.empty")
    if len(text) > MAX_TEXT:
        raise ChatError("chat.error.too_long")
    if contains_worker_name(session, text):
        raise ChatError("chat.error.name")
    message = ChatMessage(at=at, author=ChatAuthor.OWNER, text=text, screen=screen)
    session.add(message)
    session.flush()
    record_event(
        session,
        kind="chat.message",
        entity="chat",
        entity_id=message.id,
        actor=actor,
        payload={"text": text, "screen": screen},
    )
    return message


def unanswered(session: Session) -> ChatMessage | None:
    """Dernier message de la propriétaire s'il n'a pas de réponse : en panne, ou en route. La
    réponse tardive à un message précédent ne compte pas."""
    last = (
        session.query(ChatMessage)
        .filter_by(author=ChatAuthor.OWNER)
        .order_by(ChatMessage.id.desc())
        .first()
    )
    if last is None or session.query(ChatMessage).filter_by(reply_to_id=last.id).first():
        return None
    return last


def current_outage(session: Session) -> str | None:
    last = unanswered(session)
    return last.outage if last else None


def _card_note(card: ChatCard) -> str:
    state = {
        ChatCardStatus.PENDING: "en attente de confirmation",
        ChatCardStatus.CONFIRMED: "confirmée et enregistrée",
        ChatCardStatus.REFUSED: "refusée par la propriétaire, rien n'est enregistré",
        ChatCardStatus.REPLACED: "remplacée par une carte plus récente",
        ChatCardStatus.INVALID: "refusée par la vérification, rien n'est enregistré",
    }[card.status]
    kind = "création d'un ordre" if card.kind is ChatCardKind.ORDER else "lancement d'un ordre"
    note = f"Carte n° {card.id}, {kind} {json.dumps(card.payload, ensure_ascii=False)} : {state}."
    if card.order_id is not None:
        note += f" C'est l'ordre n° {card.order_id}."
    return f"<suivi>{note}</suivi>"


def conversation(
    session: Session, message: ChatMessage, *, at: datetime, locale: str
) -> list[dict[str, Any]]:
    """Derniers échanges envoyés au modèle, en texte. Un message refusé par le modèle n'est pas
    renvoyé, ni un ancien message qui contient le prénom d'une ouvrière ajoutée depuis."""
    rows = (
        session.query(ChatMessage)
        .filter(ChatMessage.id < message.id)
        .order_by(ChatMessage.id.desc())
        .limit(HISTORY - 1)
        .all()
    )[::-1]
    entries: list[dict[str, Any]] = []
    for row in rows:
        if row.outage == "refusal" or contains_worker_name(session, row.text):
            continue
        role = "user" if row.author is ChatAuthor.OWNER else "assistant"
        if row.text:
            entries.append({"role": role, "content": row.text})
        entries += [{"role": "user", "content": _card_note(c)} for c in row.cards]
    entries = entries[-(HISTORY - 1) :]
    while entries and entries[0]["role"] != "user":
        entries.pop(0)
    now = to_local(at)
    weekday = translate(locale, f"date.weekday.{now.weekday()}")
    context = (
        f"<contexte>Nous sommes {weekday} {now.date().isoformat()}, {now:%H:%M}. "
        f"Écran ouvert : {_describe_screen(message.screen or '/', locale)}.</contexte>"
    )
    return [*entries, {"role": "user", "content": f"{context}\n\n{message.text}"}]


def record_turn(
    session: Session,
    message_id: int,
    turn: ChatTurn,
    draft: Draft | None,
    *,
    at: datetime,
    model: str,
    max_steps: int,
) -> None:
    """Trace le tour, puis enregistre la réponse et sa carte, ou la cause de la panne."""
    proposed: dict[str, Any] | None = None
    if draft is not None and turn.answer is not None:
        proposed = {"kind": kind_of(draft).value, "payload": draft.model_dump(mode="json")}
    record_event(
        session,
        kind="chat.turn",
        entity="chat",
        entity_id=message_id,
        actor="agent",
        payload={
            "model": model,
            "max_steps": max_steps,
            "steps": turn.steps,
            "input_tokens": turn.input_tokens,
            "output_tokens": turn.output_tokens,
            "error": turn.outage,
            "answer": turn.answer,
            "card": proposed,
            "transcript": turn.transcript,
        },
    )
    if session.query(ChatMessage).filter_by(reply_to_id=message_id).first() is not None:
        return  # deux essais simultanés : la première réponse compte
    session.get_one(ChatMessage, message_id).outage = turn.outage
    if turn.answer is None:
        return
    answer = ChatMessage(at=at, author=ChatAuthor.AGENT, text=turn.answer, reply_to_id=message_id)
    session.add(answer)
    session.flush()
    if proposed is None:
        return
    for old in session.query(ChatCard).filter_by(status=ChatCardStatus.PENDING).all():
        _close(session, old, ChatCardStatus.REPLACED, at=at, actor="agent")
    card = ChatCard(
        message_id=answer.id, kind=ChatCardKind(proposed["kind"]), payload=proposed["payload"]
    )
    session.add(card)
    session.flush()
    _trace_card(session, card, "proposed", actor="agent", payload=proposed)


# Cartes ---------------------------------------------------------------------------------------
def _trace_card(
    session: Session, card: ChatCard, what: str, *, actor: str, payload: dict[str, Any]
) -> None:
    record_event(
        session,
        kind=f"chat.card_{what}",
        entity="chat_card",
        entity_id=card.id,
        actor=actor,
        payload=payload,
    )


def _close(
    session: Session,
    card: ChatCard,
    status: ChatCardStatus,
    *,
    at: datetime,
    actor: str,
    order_id: int | None = None,
    error: dict[str, Any] | None = None,
) -> bool:
    """Ferme la carte si elle attend encore. La base tranche, pas l'objet en mémoire : une
    carte ne sert qu'une fois, même si deux confirmations arrivent ensemble."""
    closed = session.execute(
        update(ChatCard)
        .where(ChatCard.id == card.id, ChatCard.status == ChatCardStatus.PENDING)
        .values(status=status, decided_at=at, order_id=order_id, error=error)
        .execution_options(synchronize_session=False)
    )
    if closed.rowcount != 1:  # type: ignore[attr-defined]
        return False
    session.refresh(card)
    payload: dict[str, Any] = {"order_id": order_id} if order_id is not None else {}
    _trace_card(session, card, status.value, actor=actor, payload=payload | (error or {}))
    return True


def confirm_card(
    session: Session, shop: ShopGateway, card: ChatCard, *, at: datetime, actor: str
) -> bool:
    """Revérifie puis enregistre, avec les fonctions des formulaires. Faux : la carte était déjà
    fermée, l'appelant annule toute la transaction. `CardRefusedError` : le code refuse."""
    if card.status is not ChatCardStatus.PENDING:
        return False
    draft = DRAFTS[card.kind].model_validate(card.payload)
    if isinstance(draft, OrderDraft):
        with order_errors():
            article, quantities = order_request(session, draft, workshop_day(at))
            order = create_order(
                session,
                shop,
                article,
                quantities,
                draft.due_date,
                urgent=draft.urgent,
                actor=actor,
            )
    else:
        order = launch_request(session, draft)
        launch_order(session, order, actor=actor)
    return _close(session, card, ChatCardStatus.CONFIRMED, at=at, actor=actor, order_id=order.id)


def refuse_card(session: Session, card: ChatCard, *, at: datetime, actor: str) -> bool:
    return _close(session, card, ChatCardStatus.REFUSED, at=at, actor=actor)


def invalidate_card(
    session: Session, card: ChatCard, error: CardRefusedError, *, at: datetime, actor: str
) -> bool:
    detail = {"key": error.key, "params": error.params}
    return _close(session, card, ChatCardStatus.INVALID, at=at, actor=actor, error=detail)


# Affichage ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class CardView:
    id: int
    kind: str
    status: str
    article: str
    order_id: int | None  # ordre à lancer, ou ordre créé
    lines: list[tuple[str, int]]
    due_date: date
    urgent: bool
    error: dict[str, Any] | None


@dataclass(frozen=True)
class MessageView:
    author: str
    text: str
    cards: list[CardView]


@dataclass(frozen=True)
class ChatView:
    messages: list[MessageView]
    outage: str | None
    waiting: bool  # message sans réponse ni panne : réponse en route


def _card_view(session: Session, card: ChatCard) -> CardView:
    draft = DRAFTS[card.kind].model_validate(card.payload)
    order_id: int | None
    if isinstance(draft, LaunchDraft):
        order = session.get_one(ProductionOrder, draft.order_id)
        name, due, urgent, order_id = order.article.name, order.due_date, order.urgent, order.id
        lines = [(line.variant.sku, line.quantity) for line in order.lines]
    else:
        name = session.get_one(Article, draft.article_id).name
        due, urgent, order_id = draft.due_date, draft.urgent, card.order_id
        lines = [(line.sku, line.quantity) for line in draft.lines]
    return CardView(
        id=card.id,
        kind=card.kind.value,
        status=card.status.value,
        article=name,
        order_id=order_id,
        lines=lines,
        due_date=due,
        urgent=urgent,
        error=card.error,
    )


def build_chat(session: Session) -> ChatView:
    rows = session.query(ChatMessage).order_by(ChatMessage.id.desc()).limit(SHOWN).all()[::-1]
    last = unanswered(session)
    return ChatView(
        messages=[
            MessageView(m.author.value, m.text, [_card_view(session, c) for c in m.cards])
            for m in rows
        ],
        outage=last.outage if last else None,
        waiting=last is not None and last.outage is None,
    )
