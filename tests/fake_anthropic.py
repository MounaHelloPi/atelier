"""Faux client Anthropic pour les tests : réponses écrites à l'avance, aucun appel réseau."""

import copy
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import anthropic
import httpx2 as httpx

from atelier.llm.anthropic import AnthropicModel


@dataclass
class Usage:
    input_tokens: int = 100
    output_tokens: int = 50
    cache_read_input_tokens: int | None = None
    cache_creation_input_tokens: int | None = None


@dataclass
class Response:
    content: list[dict[str, Any]]
    stop_reason: str = "tool_use"
    usage: Usage = field(default_factory=Usage)


def tool_use(name: str, payload: dict[str, Any] | None = None, use_id: str = "t") -> dict[str, Any]:
    return {"type": "tool_use", "id": f"{use_id}-{name}", "name": name, "input": payload or {}}


def submit(assignments: list[tuple[int, str, int]], **extra: Any) -> Response:
    payload = {
        "assignments": [{"card_id": c, "worker_code": w, "position": p} for c, w, p in assignments],
        "unassigned": extra.get("unassigned", []),
        "alerts": extra.get("alerts", []),
        "summary": extra.get("summary", ""),
    }
    return Response(content=[tool_use("submit_plan", payload)])


def reading() -> Response:
    return Response(
        content=[
            {"type": "text", "text": "Je lis la situation."},
            tool_use("list_workers", use_id="a"),
            tool_use("list_cards", use_id="b"),
        ]
    )


class FakeStream:
    """La même réponse, mot par mot."""

    def __init__(self, response: Response) -> None:
        self.response = response

    @property
    def text_stream(self) -> Iterator[str]:
        for block in self.response.content:
            if block["type"] == "text":
                yield from re.findall(r"\S+\s*|\s+", block["text"])

    def get_final_message(self) -> Response:
        return self.response


class FakeMessages:
    def __init__(self, script: list[Response | Exception]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Response:
        self.calls.append(copy.deepcopy(kwargs))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    @contextmanager
    def stream(self, **kwargs: Any) -> Iterator[FakeStream]:
        yield FakeStream(self.create(**kwargs))

    def sent_text(self) -> str:
        return json.dumps(self.calls, default=str, ensure_ascii=False)


def system_text(call: dict[str, Any]) -> str:
    """Texte de la consigne envoyée, quelle que soit sa forme (blocs avec repère de cache)."""
    system = call["system"]
    return system if isinstance(system, str) else "".join(b["text"] for b in system)


class FakeClient(AnthropicModel):
    """Le vrai adaptateur Anthropic, sur un faux SDK : les tests voient la requête envoyée."""

    def __init__(self, *script: Response | Exception, model: str = "claude-sonnet-5-5") -> None:
        self.messages = FakeMessages(list(script))
        super().__init__(self, model)


def connection_error() -> anthropic.APIConnectionError:
    return anthropic.APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))


def credit_error() -> anthropic.BadRequestError:
    """Crédit épuisé : l'API répond 400 avec « credit balance is too low »."""
    request = httpx.Request("POST", "https://example.invalid")
    message = "Your credit balance is too low to access the Anthropic API."
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    response = httpx.Response(400, request=request, json=body)
    return anthropic.BadRequestError(message, response=response, body=body)
