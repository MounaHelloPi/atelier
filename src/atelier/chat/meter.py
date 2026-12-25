"""Compteur de l'assistant (tâche 8.13) : tokens, taille du contexte et outils appelés.

Pendant une réponse, la boucle d'outils donne ses chiffres après chaque appel au modèle ; ils
restent en mémoire, le temps de la réponse. Ensuite, tout se lit dans le journal (`chat.turn`).
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atelier.chat.agent import ChatTurn
from atelier.clock import from_local, workshop_day
from atelier.models import Event, Setting

KEY = "assistant_meter"
TURN = "chat.turn"
# Fenêtre de contexte des modèles Claude utilisables ici, en tokens (documentation d'Anthropic).
CONTEXT_WINDOW = 1_000_000
_COUNTED = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


@dataclass(frozen=True)
class Meter:
    context: int  # ce que le modèle a lu et écrit à son dernier appel
    read: int  # toute la demande, cache compris
    cached: int  # dont relu dans le cache, bien moins cher
    written: int
    tools: tuple[str, ...]  # dans l'ordre des appels
    today: int  # toutes les demandes du jour, celle-ci comprise
    running: bool = False

    @property
    def window(self) -> int:
        return CONTEXT_WINDOW


def _meter(turn: ChatTurn, before: int, *, running: bool) -> Meter:
    read = turn.input_tokens + turn.cache_read_tokens + turn.cache_write_tokens
    return Meter(
        context=turn.context_tokens,
        read=read,
        cached=turn.cache_read_tokens,
        written=turn.output_tokens,
        tools=tuple(turn.tools),
        today=before + read + turn.output_tokens,
        running=running,
    )


class LiveMeter:
    """Chiffres de la réponse en cours. Un seul objet remplacé d'un coup : le fil qui appelle le
    modèle l'écrit, celui qui sert l'écran le lit."""

    def __init__(self) -> None:
        self._now: Meter | None = None

    @property
    def now(self) -> Meter | None:
        return self._now

    def start(self, before: int) -> Callable[[ChatTurn], None]:
        def show(turn: ChatTurn) -> None:
            self._now = _meter(turn, before, running=True)

        show(ChatTurn())
        return show

    def stop(self) -> None:
        self._now = None


def tokens_today(session: Session, at: datetime) -> int:
    day = workshop_day(at)
    start = from_local(datetime.combine(day, time()))
    end = from_local(datetime.combine(day + timedelta(days=1), time()))
    counts = [func.coalesce(func.sum(Event.payload[key].as_integer()), 0) for key in _COUNTED]
    row = session.execute(
        select(*counts).where(Event.kind == TURN, Event.at >= start, Event.at < end)
    ).one()
    return sum(row)


def last_meter(session: Session, at: datetime) -> Meter:
    """La dernière demande, lue au journal ; des zéros si l'assistant n'a jamais servi."""
    last = session.scalars(select(Event).filter_by(kind=TURN).order_by(Event.id.desc())).first()
    today = tokens_today(session, at)
    if last is None:
        return Meter(0, 0, 0, 0, (), today)
    p = last.payload
    read = p["input_tokens"] + p.get("cache_read_tokens", 0) + p.get("cache_write_tokens", 0)
    return Meter(
        context=p.get("context_tokens", 0),
        read=read,
        cached=p.get("cache_read_tokens", 0),
        written=p["output_tokens"],
        tools=tuple(p.get("tools", ())),
        today=today,
    )


@dataclass(frozen=True)
class ToolCall:
    name: str
    asked: str = ""  # vide : l'outil a été appelé sans précision
    answered: str = ""  # vide : la réponse n'est pas au journal
    refused: bool = False


@dataclass(frozen=True)
class PastTurn:
    at: datetime
    read: int
    written: int
    tools: tuple[ToolCall, ...]


def _readable(text: str) -> str:
    """Du JSON mis à la ligne ; une phrase reste telle quelle."""
    try:
        return json.dumps(json.loads(text), ensure_ascii=False, indent=2)
    except ValueError:
        return text


def _tool_calls(payload: dict[str, Any]) -> tuple[ToolCall, ...]:
    """Appels d'une demande, dans l'ordre, avec leur réponse. La conversation d'avant n'est gardée
    qu'en texte : tous les blocs d'outils de la transcription sont donc de cette demande."""
    blocks = [
        block
        for message in payload.get("transcript", ())
        if isinstance(message["content"], list)
        for block in message["content"]
    ]
    results = {b["tool_use_id"]: b for b in blocks if b.get("type") == "tool_result"}
    calls = []
    for block in blocks:
        if block.get("type") != "tool_use":
            continue
        result = results.get(block["id"], {})
        asked = block.get("input")
        calls.append(
            ToolCall(
                name=block["name"],
                asked=json.dumps(asked, ensure_ascii=False, indent=2) if asked else "",
                answered=_readable(result.get("content", "")),
                refused=result.get("is_error", False),
            )
        )
    # Anciennes demandes sans transcription : les noms seulement.
    return tuple(calls) or tuple(ToolCall(name) for name in payload.get("tools", ()))


def meter_history(session: Session, limit: int = 10) -> list[PastTurn]:
    """Les dernières demandes, la plus récente d'abord, lues au journal."""
    events = session.scalars(
        select(Event).filter_by(kind=TURN).order_by(Event.id.desc()).limit(limit)
    )
    past = []
    for e in events:
        p = e.payload
        read = p["input_tokens"] + p.get("cache_read_tokens", 0) + p.get("cache_write_tokens", 0)
        past.append(PastTurn(e.at, read, p["output_tokens"], _tool_calls(p)))
    return past


def meter_on(session: Session) -> bool:
    """Affiché, sauf si la propriétaire l'a coupé dans « Paramètres »."""
    chosen = session.get(Setting, KEY)
    return chosen is None or chosen.value == "on"


def set_meter(session: Session, on: bool) -> None:
    session.merge(Setting(key=KEY, value="on" if on else "off"))
