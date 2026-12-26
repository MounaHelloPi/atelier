"""Conversation gardée en base et cartes de confirmation (ADR 0025).

Un message suit trois temps, comme le plan : enregistré dans une transaction courte, envoyé au
modèle hors transaction, puis réponse et trace dans une autre transaction courte.
"""

import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from atelier.chat.agent import ChatTurn
from atelier.chat.changes import (
    ChangesDraft,
    LotLine,
    LotResult,
    apply_changes,
    can_undo,
    confirm_changes,
    undo_changes,
)
from atelier.chat.tools import (
    DRAFTS,
    ArticleDraft,
    CardRefusedError,
    CutDraft,
    Draft,
    IncidentDraft,
    LaunchDraft,
    OperationDraft,
    OrderDraft,
    PlanDraft,
    SheetDraft,
    ShipmentDraft,
    SkillsDraft,
    incident_text,
    kind_of,
    launch_request,
    operation_request,
    order_errors,
    order_request,
    save_cut,
    sheet_request,
    skills_request,
    validate_shipment_of,
    waiting_plan,
)
from atelier.clock import to_local, workshop_day
from atelier.db import trial
from atelier.events import record_event
from atelier.i18n import translate
from atelier.models import (
    Article,
    Blockage,
    Card,
    ChatAuthor,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    ChatMessage,
    Event,
    Machine,
    Operation,
    Plan,
    PlanStatus,
    ProductionOrder,
    Punch,
    Worker,
)
from atelier.names import worker_names
from atelier.orders import (
    create_article,
    create_operation,
    create_order,
    get_tech_sheet,
    launch_order,
    save_tech_sheet,
)
from atelier.picks import put_urgent_first
from atelier.planning.incidents import report_described_incident
from atelier.planning.service import (
    Decision,
    PlanRefusedError,
    current_plan,
    invalidate_plan,
    plan_changes,
    reject_plan,
    set_skills,
    validate_plan,
)
from atelier.shipments import ShipmentChoice, ready_to_ship, surplus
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
    r"/plan/manuel",
    r"/ordres/nouveau(?:/articles/\d+)?",
    r"/ordres/urgence",
    r"/(?:assistant|a-faire|envois|ordres|planifier|plan|ouvrieres|machines|articles|operations"
    r"|parametres)",
]
_SCREEN_KEYS = {
    "a-faire": "todo.title",
    "envois": "shipment.title",
    "ordres": "nav.orders",
    "planifier": "nav.plan_work",
    "plan": "nav.day_plan",
    "ouvrieres": "nav.workers",
    "machines": "nav.machines",
    "articles": "nav.sheets",
    "operations": "nav.operations",
    "parametres": "settings.title",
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
    key = _SCREEN_KEYS.get(parts[0])
    return translate(locale, key) if key else "accueil"


# Messages ---------------------------------------------------------------------------------
def add_message(
    session: Session, text: str, *, screen: str, at: datetime, actor: str
) -> ChatMessage:
    """Refus avant tout envoi et sans rien enregistrer."""
    text = text.strip()
    if not text:
        raise ChatError("chat.error.empty")
    if len(text) > MAX_TEXT:
        raise ChatError("chat.error.too_long")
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


def _card_note(card: ChatCard, names: dict[str, str]) -> str:
    state = {
        ChatCardStatus.PENDING: "en attente de confirmation",
        ChatCardStatus.CONFIRMED: "confirmée et enregistrée",
        ChatCardStatus.REFUSED: "refusée par la propriétaire, rien n'est enregistré",
        ChatCardStatus.REPLACED: "remplacée par une carte plus récente",
        ChatCardStatus.INVALID: "refusée par la vérification, rien n'est enregistré",
        ChatCardStatus.UNDONE: "enregistrée, puis annulée en bloc : tout est revenu en arrière",
    }[card.status]
    kind = {
        ChatCardKind.ORDER: "création d'un ordre",
        ChatCardKind.LAUNCH: "lancement d'un ordre",
        ChatCardKind.INCIDENT: "signalement d'un imprévu",
        ChatCardKind.PLAN: "validation d'un plan",
        ChatCardKind.SKILLS: "changement des compétences d'une ouvrière",
        ChatCardKind.OPERATION: "création d'une opération",
        ChatCardKind.ARTICLE: "création d'un article",
        ChatCardKind.SHEET: "fiche technique d'un article",
        ChatCardKind.CUT: "quantité coupée",
        ChatCardKind.SHIPMENT: "envoi en stock",
        ChatCardKind.CHANGES: "lot de changements avec son plan",
    }[card.kind]
    payload = card.payload
    if card.kind is ChatCardKind.CHANGES:  # sans le plan détaillé : get_plan le donne
        payload = {k: payload["result"][k] for k in ("facts", "effects")}
    elif card.kind is ChatCardKind.SKILLS:
        payload = {k: v for k, v in payload.items() if k != "worker_code"}
        payload = {"worker": names.get(card.payload["worker_code"]), **payload}
    note = f"Carte n° {card.id}, {kind} {json.dumps(payload, ensure_ascii=False)} : {state}."
    if card.order_id is not None:
        note += f" C'est l'ordre n° {card.order_id}."
    if card.incident_id is not None:
        note += f" C'est l'imprévu n° {card.incident_id}."
    return f"<suivi>{note}</suivi>"


def conversation(
    session: Session, message: ChatMessage, *, at: datetime, locale: str
) -> list[dict[str, Any]]:
    """Derniers échanges envoyés au modèle, en texte. Un message refusé par le modèle n'est pas
    renvoyé."""
    rows = (
        session.query(ChatMessage)
        .filter(ChatMessage.id < message.id)
        .order_by(ChatMessage.id.desc())
        .limit(HISTORY - 1)
        .all()
    )[::-1]
    names = worker_names(session)
    entries: list[dict[str, Any]] = []
    for row in rows:
        if row.outage == "refusal":
            continue
        role = "user" if row.author is ChatAuthor.OWNER else "assistant"
        if row.text:
            entries.append({"role": role, "content": row.text})
        entries += [{"role": "user", "content": _card_note(c, names)} for c in row.cards]
    entries = entries[-(HISTORY - 1) :]
    while entries and entries[0]["role"] != "user":
        entries.pop(0)
    recent = _facts_since(session, rows[0].id if rows else message.id)
    now = to_local(at)
    weekday = translate(locale, f"date.weekday.{now.weekday()}")
    context = (
        f"<contexte>Nous sommes {weekday} {now.date().isoformat()}, {now:%H:%M}. "
        f"Écran ouvert : {_describe_screen(message.screen or '/', locale)}.</contexte>"
    )
    if recent:
        context += (
            "\n<faits_recents>Enregistrés dans l'atelier pendant cette conversation, du plus "
            "ancien au plus récent ; ils priment sur ce qui a été dit avant :\n"
            + "\n".join(f"- {fact}" for fact in recent)
            + "</faits_recents>"
        )
    return [*entries, {"role": "user", "content": f"{context}\n\n{message.text}"}]


def _facts_since(session: Session, message_id: int) -> list[str]:
    """Ce qui a changé par formulaire ou au pointage depuis le premier message envoyé (ADR 0039).
    Sans cela, l'agent croit encore en panne une machine réparée."""
    start = (
        session.query(Event.id)
        .filter_by(kind="chat.message", entity="chat", entity_id=message_id)
        .scalar()
    )
    events = (
        session.query(Event)
        .filter(Event.id > (start or 0), Event.kind.in_(_FACTS))
        .order_by(Event.id.desc())
        .limit(MAX_FACTS)
        .all()
    )
    return [fact for e in reversed(events) if (fact := _FACTS[e.kind](session, e)) is not None]


def _who(session: Session, code: str) -> str:
    return worker_names(session).get(code, code)


def _punch_fact(session: Session, event: Event) -> str | None:
    label = {
        "arrival": "arrivée",
        "departure": "départ",
        "exit": "sortie",
        "return": "retour de sortie",
    }.get(event.payload["kind"])
    punch = session.get(Punch, event.entity_id)
    if label is None or punch is None:
        return None
    return f"{_who(session, session.get_one(Worker, punch.worker_id).code)} : {label}"


def _correction_fact(session: Session, event: Event) -> str | None:
    if event.payload["action"] != "cancel" or (fact := _punch_fact(session, event)) is None:
        return None
    return f"{fact} annulé par la propriétaire"


def _blockage_fact(session: Session, event: Event) -> str:
    blockage = session.get_one(Blockage, event.entity_id)
    if blockage.operation_id is not None:
        target = f"opération {session.get_one(Operation, blockage.operation_id).code}"
    else:
        target = f"carte {blockage.card_id}"
    state = "déclaré" if event.kind == "blockage.opened" else "levé, le travail peut reprendre"
    return f"blocage {state} : {target}, cause {blockage.cause.value}"


def _machine_fact(session: Session, event: Event) -> str:
    name = session.get_one(Machine, event.entity_id).name
    code = (event.payload or {}).get("worker")
    worker = _who(session, code) if code else None
    state = {
        "machine.down": f"en panne, {worker} n'y travaille plus" if worker else "en panne",
        "machine.running": "en marche",
        "machine.removed": "retirée",
        "machine.placed": f"{worker} y travaille d'habitude",
        "machine.freed": f"{worker} n'y travaille plus d'habitude",
    }[event.kind]
    return f"machine {event.entity_id} ({name}) : {state}"


def _urgency_fact(session: Session, event: Event) -> str:
    return f"ordre {event.entity_id} : {'urgent' if event.payload['urgent'] else 'plus urgent'}"


def _order_fact(session: Session, event: Event) -> str | None:
    label = {"launched": "lancé", "cancelled": "annulé"}.get(event.payload["to"])
    return f"ordre {event.entity_id} : {label}" if label else None


MAX_FACTS = 15  # les plus récents : borne le coût d'un message
_FACTS: dict[str, Callable[[Session, Event], str | None]] = {
    "punch.recorded": _punch_fact,
    "punch.corrected": _correction_fact,
    "blockage.opened": _blockage_fact,
    "blockage.closed": _blockage_fact,
    "machine.down": _machine_fact,
    "machine.running": _machine_fact,
    "machine.removed": _machine_fact,
    "machine.placed": _machine_fact,
    "machine.freed": _machine_fact,
    "plan.released": lambda session, event: (
        f"panne : les lots de {_who(session, event.payload['worker'])} sont de nouveau à faire"
    ),
    "order.urgency_changed": _urgency_fact,
    "order.status_changed": _order_fact,
    "order.suspended": lambda _, event: f"ordre {event.entity_id} : suspendu, rien n'y commence",
    "order.resumed": lambda _, event: f"ordre {event.entity_id} : reprend",
    "order.corrected": lambda _, event: f"ordre {event.entity_id} : corrigé par la propriétaire",
    "plan.validated": lambda _, event: "nouveau plan validé",
    "plan.restored": lambda _, event: "plan précédent remis en service",
}


def record_turn(
    session: Session,
    message_id: int,
    turn: ChatTurn,
    draft: Draft | None,
    *,
    at: datetime,
    max_steps: int,
) -> bool:
    """Trace le tour, puis enregistre la réponse et sa carte, ou la cause de la panne. Vrai : la
    réponse est enregistrée, la suite (demander un plan) peut se faire."""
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
            "model": turn.model,
            # Modèles essayés avant, sans réponse (ADR 0063).
            "fallbacks": [asdict(f) for f in turn.fallbacks],
            "max_steps": max_steps,
            "steps": turn.steps,
            **turn.tokens(),
            "context_tokens": turn.context_tokens,
            "calls": turn.calls,
            "tools": turn.tools,
            "error": turn.outage,
            "error_detail": turn.outage_detail,
            "answer": turn.answer,
            "card": proposed,
            "transcript": turn.transcript,
        },
    )
    if session.query(ChatMessage).filter_by(reply_to_id=message_id).first() is not None:
        return False  # deux essais simultanés : la première réponse compte
    session.get_one(ChatMessage, message_id).outage = turn.outage
    if turn.answer is None:
        return False
    answer = ChatMessage(at=at, author=ChatAuthor.AGENT, text=turn.answer, reply_to_id=message_id)
    session.add(answer)
    session.flush()
    if draft is not None:
        add_card(session, answer, draft, at=at)
    return True


# Cartes ---------------------------------------------------------------------------------------
def add_card(session: Session, message: ChatMessage, draft: Draft, *, at: datetime) -> None:
    """Carte en attente sous un message de l'agent ; elle remplace celle qui attendait."""
    proposed = {"kind": kind_of(draft).value, "payload": draft.model_dump(mode="json")}
    for old in session.query(ChatCard).filter_by(status=ChatCardStatus.PENDING).all():
        _close(session, old, ChatCardStatus.REPLACED, at=at, actor="agent")
    card = ChatCard(message_id=message.id, kind=kind_of(draft), payload=proposed["payload"])
    session.add(card)
    session.flush()
    _trace_card(session, card, "proposed", actor="agent", payload=proposed)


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
    incident_id: int | None = None,
    error: dict[str, Any] | None = None,
) -> bool:
    """Ferme la carte si elle attend encore. La base tranche, pas l'objet en mémoire : une
    carte ne sert qu'une fois, même si deux confirmations arrivent ensemble."""
    closed = session.execute(
        update(ChatCard)
        .where(ChatCard.id == card.id, ChatCard.status == ChatCardStatus.PENDING)
        .values(
            status=status, decided_at=at, order_id=order_id, incident_id=incident_id, error=error
        )
        .execution_options(synchronize_session=False)
    )
    if closed.rowcount != 1:  # type: ignore[attr-defined]
        return False
    session.refresh(card)
    saved = {"order_id": order_id, "incident_id": incident_id}
    payload: dict[str, Any] = {k: v for k, v in saved.items() if v is not None}
    _trace_card(session, card, status.value, actor=actor, payload=payload | (error or {}))
    return True


def confirm_card(
    session: Session,
    shop: ShopGateway,
    card: ChatCard,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    choice: ShipmentChoice | None = None,
    locale: str = "fr",
) -> bool:
    """Revérifie puis enregistre, avec les fonctions des formulaires. Faux : la carte était déjà
    fermée, l'appelant annule toute la transaction. `CardRefusedError` : le code refuse.
    `StaleChangesError` : le lot ne donnerait plus ce que la carte montre, à proposer de nouveau.
    `choice` : bouton d'envoi choisi par la propriétaire quand il y a un surplus."""
    if card.status is not ChatCardStatus.PENDING:
        return False
    draft = DRAFTS[card.kind].model_validate(card.payload)
    order_id = incident_id = None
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
        order_id = order.id
    elif isinstance(draft, LaunchDraft):
        order = launch_request(session, draft)
        launch_order(session, order, actor=actor)
        if order.urgent:
            put_urgent_first(session, workshop_day(at), order.id, actor=actor)
        order_id = order.id
    elif isinstance(draft, IncidentDraft):
        text = incident_text(draft)
        incident_id = report_described_incident(session, text, at=at, actor=actor).id
    elif isinstance(draft, SkillsDraft):
        worker, operation_ids, can_cut = skills_request(session, draft)
        set_skills(session, worker, operation_ids, can_cut=can_cut, actor=actor)
    elif isinstance(draft, OperationDraft):
        operation_request(session, draft)
        create_operation(session, draft.code, draft.name, actor=actor)
    elif isinstance(draft, ArticleDraft):
        create_article(session, draft.name, actor=actor)
    elif isinstance(draft, SheetDraft):
        article, instructions, steps = sheet_request(session, draft)
        save_tech_sheet(session, article, instructions=instructions, steps=steps, actor=actor)
    elif isinstance(draft, CutDraft):
        sizes = draft.batch_sizes or [draft.cut_quantity]
        save_cut(session, draft, batch_sizes=sizes, actor=actor)
    elif isinstance(draft, ShipmentDraft):
        order_id = validate_shipment_of(session, draft, actor=actor, choice=choice).id
    elif isinstance(draft, ChangesDraft):
        confirm_changes(
            session,
            shop,
            card,
            draft,
            at=at,
            min_batches=min_batches,
            actor=actor,
            locale=locale,
        )
    else:
        plan = waiting_plan(session, draft)
        try:
            validate_plan(session, plan, at=at, min_batches=min_batches, actor=actor)
        except PlanRefusedError as err:
            raise CardRefusedError("chat.card.error.plan", violations=err.violations) from err
    return _close(
        session,
        card,
        ChatCardStatus.CONFIRMED,
        at=at,
        actor=actor,
        order_id=order_id,
        incident_id=incident_id,
    )


def renew_changes(
    session: Session,
    shop: ShopGateway,
    card: ChatCard,
    *,
    at: datetime,
    min_batches: int,
    locale: str,
) -> None:
    """Lot périmé (ADR 0039) : rien n'est appliqué ; les mêmes changements sont simulés sur
    l'atelier d'aujourd'hui et montrés dans une nouvelle carte."""
    changes = ChangesDraft.model_validate(card.payload).changes
    with trial(session):
        result = apply_changes(
            session, shop, changes, at=at, min_batches=min_batches, actor="chat", locale=locale
        ).result
    if card.status is not ChatCardStatus.PENDING:
        return  # décidée entre-temps par un autre clic
    message = ChatMessage(
        at=at, author=ChatAuthor.AGENT, text=translate(locale, "chat.changes.renewed")
    )
    session.add(message)
    session.flush()
    add_card(session, message, ChangesDraft(changes=changes, result=result), at=at)


def undo_card(
    session: Session,
    card: ChatCard,
    *,
    at: datetime,
    min_batches: int,
    actor: str,
    locale: str,
) -> tuple[bool, Decision | None]:
    """Annule en bloc un lot enregistré. Faux : la carte n'est pas, ou plus, un lot enregistré.
    Une `Decision` : le plan d'avant ne va plus, un nouveau attend la propriétaire."""
    if card.kind is not ChatCardKind.CHANGES:
        return False, None
    closed = session.execute(
        update(ChatCard)
        .where(ChatCard.id == card.id, ChatCard.status == ChatCardStatus.CONFIRMED)
        .values(status=ChatCardStatus.UNDONE, decided_at=at)
        .execution_options(synchronize_session=False)
    )
    if closed.rowcount != 1:  # type: ignore[attr-defined]
        return False, None
    session.refresh(card)
    decision = undo_changes(
        session, card.id, at=at, min_batches=min_batches, actor=actor, locale=locale
    )
    _trace_card(session, card, ChatCardStatus.UNDONE.value, actor=actor, payload={})
    return True, decision


def _plan_of(session: Session, card: ChatCard) -> Plan | None:
    """Plan de la carte s'il attend encore : il a pu être décidé sur l'écran Plan."""
    if card.kind is not ChatCardKind.PLAN:
        return None
    plan = session.get_one(Plan, PlanDraft.model_validate(card.payload).plan_id)
    return plan if plan.status is PlanStatus.PROPOSED else None


def refuse_card(session: Session, card: ChatCard, *, at: datetime, actor: str) -> bool:
    """Refuser la carte d'un plan refuse le plan, comme sur l'écran Plan."""
    if not _close(session, card, ChatCardStatus.REFUSED, at=at, actor=actor):
        return False
    if (plan := _plan_of(session, card)) is not None:
        reject_plan(session, plan, actor=actor)
    return True


def invalidate_card(
    session: Session, card: ChatCard, error: CardRefusedError, *, at: datetime, actor: str
) -> bool:
    """Ferme la carte avec sa raison ; un plan que l'atelier a dépassé n'est plus affiché."""
    reasons = [v.model_dump(mode="json") for v in error.violations]
    detail = {"key": error.key, "params": error.params, "violations": reasons}
    if not _close(session, card, ChatCardStatus.INVALID, at=at, actor=actor, error=detail):
        return False
    if error.violations and (plan := _plan_of(session, card)) is not None:
        invalidate_plan(session, plan, error.violations, actor=actor)
    return True


# Affichage ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class PlanLine:
    card_id: int
    operation: str | None  # None : coupe
    changed: bool  # autre ouvrière que dans le plan suivi


@dataclass(frozen=True)
class PlanView:
    id: int
    queues: list[tuple[str, list[PlanLine]]]  # ouvrière, ses cartes dans l'ordre
    unassigned: list[dict[str, Any]]
    alerts: list[str]


@dataclass(frozen=True)
class CardView:
    id: int
    kind: str
    status: str
    article: str = ""
    order_id: int | None = None  # ordre à lancer, ou ordre créé
    incident_id: int | None = None
    lines: list[tuple[str, int]] = field(default_factory=list)
    due_date: date | None = None
    urgent: bool = False
    text: str = ""
    plan: PlanView | None = None  # seulement tant que le plan attend
    error: dict[str, Any] | None = None
    worker: str = ""  # compétences : prénom
    worker_id: int | None = None
    added: str = ""  # noms des opérations
    removed: str = ""
    can_cut: bool | None = None
    name: str = ""  # opération ou article à créer
    article_id: int | None = None  # fiche
    steps: list[tuple[str, int]] = field(default_factory=list)  # opération, secondes par pièce
    replaces: bool = False  # la fiche remplace une fiche existante
    sku: str = ""  # coupe
    quantity: int = 0  # coupe : quantité coupée ; `lines` garde la commande
    ordered: int = 0
    sizes: str = ""
    surplus: list[tuple[str, int]] = field(default_factory=list)  # envoi : pièces en trop
    send_order: int = 0  # envoi : pièces de la commande seule
    lot: LotResult | None = None  # lot de changements
    lot_queues: list[tuple[str, list[LotLine]]] = field(default_factory=list)
    can_undo: bool = False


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
    worker_names: dict[str, str]


def _plan_view(session: Session, plan: Plan) -> PlanView:
    followed = current_plan(session)  # sans plan suivi, tout est nouveau : rien à signaler
    changed = {c.card_id for c in plan_changes(followed, plan)} if followed else set()
    names = worker_names(session)
    queues: dict[str, list[PlanLine]] = {}
    for a in sorted(plan.assignments, key=lambda a: (a.worker.code, a.position)):
        operation = a.card.operation.code if a.card.operation else None
        line = PlanLine(a.card_id, operation, a.card_id in changed)
        queues.setdefault(names[a.worker.code], []).append(line)
    return PlanView(plan.id, list(queues.items()), list(plan.unassigned), list(plan.alerts))


def _card_view(session: Session, card: ChatCard) -> CardView:
    draft = DRAFTS[card.kind].model_validate(card.payload)
    kind, status = card.kind.value, card.status.value
    if isinstance(draft, ChangesDraft):
        names = worker_names(session)
        queues: dict[str, list[LotLine]] = {}
        for line in draft.result.assigned:
            code = line.worker_code or ""
            queues.setdefault(names.get(code, code), []).append(line)
        return CardView(
            card.id,
            kind,
            status,
            error=card.error,
            lot=draft.result,
            lot_queues=list(queues.items()),
            can_undo=card.status is ChatCardStatus.CONFIRMED and can_undo(session, card.id),
        )
    if isinstance(draft, IncidentDraft):
        return CardView(
            card.id,
            kind,
            status,
            text=draft.description,
            incident_id=card.incident_id,
            error=card.error,
        )
    if isinstance(draft, ShipmentDraft):
        order = session.get(ProductionOrder, draft.order_id)
        ready: list[tuple[str, int]] = []
        extra: list[tuple[str, int]] = []
        if order is not None and card.status is ChatCardStatus.PENDING:
            skus = {line.variant_id: line.variant.sku for line in order.lines}
            ready = [(skus[v], q) for v, q in ready_to_ship(session, order).items()]
            extra = [(skus[v], q) for v, q in surplus(session, order).items()]
        return CardView(
            card.id,
            kind,
            status,
            error=card.error,
            article=order.article.name if order else "",
            order_id=draft.order_id if card.status is not ChatCardStatus.PENDING else None,
            ordered=draft.order_id,
            lines=ready,
            surplus=extra,
            send_order=sum(q for _, q in ready) - sum(q for _, q in extra),
        )
    if isinstance(draft, CutDraft):
        cut = session.get(Card, draft.card_id)
        return CardView(
            card.id,
            kind,
            status,
            error=card.error,
            order_id=cut.order_id if cut else None,
            sku=cut.variant.sku if cut and cut.variant else "",
            quantity=draft.cut_quantity,
            ordered=cut.quantity if cut else 0,
            sizes=", ".join(str(s) for s in draft.batch_sizes or []),
        )
    if isinstance(draft, OperationDraft):
        return CardView(card.id, kind, status, error=card.error, name=f"{draft.code} {draft.name}")
    if isinstance(draft, ArticleDraft):
        return CardView(card.id, kind, status, error=card.error, name=draft.name)
    if isinstance(draft, SheetDraft):
        article = session.get(Article, draft.article_id)
        codes = [s.operation for s in draft.steps]
        names = {o.code: o.name for o in session.query(Operation).filter(Operation.code.in_(codes))}
        return CardView(
            card.id,
            kind,
            status,
            error=card.error,
            article=article.name if article else "",
            article_id=draft.article_id,
            steps=[(names.get(s.operation, s.operation), s.seconds_per_piece) for s in draft.steps],
            text=draft.instructions or "",
            replaces=article is not None and get_tech_sheet(session, article) is not None,
        )
    if isinstance(draft, SkillsDraft):
        worker = session.query(Worker).filter_by(code=draft.worker_code).one_or_none()
        codes = [*draft.add_operations, *draft.remove_operations]
        names = {
            op.code: op.name for op in session.query(Operation).filter(Operation.code.in_(codes))
        }
        return CardView(
            card.id,
            kind,
            status,
            error=card.error,
            worker=worker_names(session).get(draft.worker_code, draft.worker_code),
            worker_id=worker.id if worker else None,
            added=", ".join(names.get(c, c) for c in draft.add_operations),
            removed=", ".join(names.get(c, c) for c in draft.remove_operations),
            can_cut=draft.can_cut,
        )
    if isinstance(draft, PlanDraft):
        shown = None
        if card.status is ChatCardStatus.PENDING:
            plan = _plan_of(session, card)
            if plan is None:
                status = "outdated"
            else:
                shown = _plan_view(session, plan)
        return CardView(card.id, kind, status, plan=shown, error=card.error)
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
        kind=kind,
        status=status,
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
        worker_names=worker_names(session),
    )
