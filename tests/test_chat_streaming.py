"""Réponse de l'assistant au fil de l'eau : texte suivi pendant l'appel, coupures en route."""

import asyncio
import json
from collections.abc import Iterator
from typing import Any

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from atelier.chat.agent import ChatTurn, run_chat
from atelier.chat.live import LiveAnswer
from atelier.i18n import translate
from atelier.llm.anthropic import AnthropicModel
from tests.test_chat import HTMX, Script, client, say, script, send, shop, use

__all__ = ["client", "script", "shop"]  # fixtures


class NoTools:
    """Outils de l'atelier, sans atelier : une seule lecture possible."""

    has_proposal = False

    def run(self, name: str, payload: dict[str, Any]) -> tuple[str, bool]:
        return "[]", False


def _event(kind: str, **data: Any) -> bytes:
    return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode()


def _start() -> bytes:
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "m",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 30, "output_tokens": 1, "cache_read_input_tokens": 7},
    }
    return _event("message_start", message=message)


def _block(index: int, block: dict[str, Any], *deltas: dict[str, Any]) -> bytes:
    return b"".join(
        [
            _event("content_block_start", index=index, content_block=block),
            *(_event("content_block_delta", index=index, delta=d) for d in deltas),
            _event("content_block_stop", index=index),
        ]
    )


def _text(index: int, *pieces: str) -> bytes:
    deltas = [{"type": "text_delta", "text": p} for p in pieces]
    return _block(index, {"type": "text", "text": ""}, *deltas)


def _stop(reason: str) -> bytes:
    delta = {"stop_reason": reason, "stop_sequence": None}
    return _event("message_delta", delta=delta, usage={"output_tokens": 12}) + _event(
        "message_stop"
    )


class Cut(httpx2.SyncByteStream):
    """Le réseau tombe après les premiers morceaux."""

    def __init__(self, begin: bytes) -> None:
        self.begin = begin

    def __iter__(self) -> Iterator[bytes]:
        yield self.begin
        raise httpx2.ReadError("connexion perdue")


def _run(*bodies: bytes | httpx2.SyncByteStream) -> tuple[ChatTurn, list[str], list[Any]]:
    """Le vrai SDK, sur un faux réseau."""
    answers, sent, seen = list(bodies), [], []

    def reply(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        body = answers.pop(0)
        headers = {"content-type": "text/event-stream"}
        if isinstance(body, bytes):
            return httpx2.Response(200, headers=headers, content=body)
        return httpx2.Response(200, headers=headers, stream=body)

    http = httpx2.Client(transport=httpx2.MockTransport(reply))
    sdk = anthropic.Anthropic(api_key="test", http_client=http)
    question = [{"role": "user", "content": "Où en est-on ?"}]
    turn = run_chat(AnthropicModel(sdk, "m"), NoTools(), question, max_steps=4, on_text=seen.append)  # type: ignore[arg-type]
    return turn, seen, sent


def test_text_grows_then_the_whole_answer_is_kept() -> None:
    tool = {"type": "tool_use", "id": "toolu_1", "name": "list_orders", "input": {}}
    empty = {"type": "input_json_delta", "partial_json": "{}"}
    turn, seen, sent = _run(
        _start() + _text(0, "Je ", "regarde.") + _block(1, tool, empty) + _stop("tool_use"),
        _start() + _text(0, "Tout ", "est ", "prêt.") + _stop("end_turn"),
    )
    assert seen == ["Je ", "Je regarde.", "Tout ", "Tout est ", "Tout est prêt."]
    assert turn.answer == "Tout est prêt." and turn.outage is None
    assert turn.tools == ["list_orders"]
    assert (turn.input_tokens, turn.output_tokens, turn.cache_read_tokens) == (60, 24, 14)
    # Les blocs renvoyés au modèle n'ont que des champs connus de l'API.
    assert sent[0]["stream"] is True
    assert sent[1]["messages"][1]["content"] == [{"type": "text", "text": "Je regarde."}, tool]


def test_network_cut_in_the_middle_is_offline() -> None:
    turn, seen, _ = _run(Cut(_start() + _text(0, "Tout ")))
    assert seen == ["Tout "]
    assert turn.answer is None and turn.outage == "offline"


@pytest.mark.parametrize(
    ("kind", "cause"), [("overloaded_error", "busy"), ("invalid_request_error", "other")]
)
def test_service_error_in_the_middle(kind: str, cause: str) -> None:
    error = _event("error", error={"type": kind, "message": "Panne"})
    turn, _, _ = _run(_start() + _text(0, "Tout ") + error)
    assert turn.answer is None and turn.outage == cause


def _follow(live: LiveAnswer, *steps: Any) -> list[str]:
    async def play() -> list[str]:
        async def write() -> None:
            for step in steps:
                await asyncio.sleep(0.02)
                step()

        writer = asyncio.create_task(write())
        events = [e async for e in live.follow(pause=0.001, start=0.1)]
        await writer
        return [json.loads(e.removeprefix("data: ")) for e in events]

    return asyncio.run(play())


def test_screen_follows_from_before_the_start_to_the_end() -> None:
    live = LiveAnswer()
    seen = _follow(
        live,
        live.start,
        lambda: live.show("Une\n"),
        lambda: live.show("Une\nligne"),
        live.stop,
    )
    assert seen == ["Une\n", "Une\nligne"]


def test_screen_does_not_wait_forever() -> None:
    assert _follow(LiveAnswer()) == []


def test_nothing_is_left_after_the_answer_or_a_failure(client: TestClient, script: Script) -> None:
    """Un suivi ouvert après coup ne reçoit pas l'ancienne réponse."""
    seen: list[str] = []
    show = LiveAnswer.show
    lives: list[LiveAnswer] = []

    def spy(self: LiveAnswer, text: str) -> None:
        lives.append(self)
        seen.append(text)
        show(self, text)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(LiveAnswer, "show", spy)
        script.next = [use("list_orders"), say("Rien en cours.")]
        page = send(client, "Où en est-on ?", headers=HTMX).text
    assert seen[-1] == "Rien en cours." and "Rien en cours." in page
    assert _follow(lives[0]) == []


def test_live_answer_is_for_the_owner_only(client: TestClient) -> None:
    client.cookies.clear()
    assert client.get("/assistant/direct").status_code == 303


def test_page_carries_the_bubbles_for_the_script(client: TestClient) -> None:
    page = client.get("/assistant").text
    template = page[page.index('<template id="chat-live">') : page.index("</template>")]
    assert template.count("data-text") == 2
    assert translate("fr", "chat.from.agent").strip() in template
