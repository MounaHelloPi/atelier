"""Fournisseurs isolés et relais (ADR 0063), sans réseau : le vrai adaptateur, un faux serveur."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atelier.chat.agent import ChatTurn, run_chat
from atelier.config import load_settings
from atelier.i18n import translate
from atelier.llm.anthropic import AnthropicModel
from atelier.llm.fallback import FallbackModel
from atelier.llm.openai_compatible import OpenAICompatibleModel, Provider
from atelier.llm.port import LanguageModel, ModelError, Request
from atelier.llm.providers import BACKUPS, GEMINI, OPENROUTER, default_model, key_name
from atelier.models import Event
from atelier.pricing import cost
from tests.fake_anthropic import FakeClient, Response, connection_error, credit_error, tool_use
from tests.test_chat import Script, client, script, send, shop
from tools.eval.__main__ import main as eval_main
from tools.eval.pace import PacedModel

__all__ = ["client", "script", "shop"]  # fixtures

SOURCES = Path(__file__).parent.parent / "src" / "atelier"
SIGNED = {"google": {"thought_signature": "abc"}}
QUESTION = [{"role": "user", "content": "Où en est-on ?"}]
TOOL = {"name": "list_orders", "description": "Ordres.", "input_schema": {"type": "object"}}


class Tools:
    """Outils de l'atelier, sans atelier."""

    has_proposal = False

    def run(self, name: str, payload: dict[str, Any]) -> tuple[str, bool]:
        return "[]", False


class Server:
    """Répond ce qui est écrit à l'avance, et garde ce qui a été demandé."""

    def __init__(self, *answers: httpx.Response | Exception) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)  # type: ignore[no-any-return]


def stream(*chunks: dict[str, Any], done: bool = True) -> httpx.Response:
    lines = [": en cours\n\n", *(f"data: {json.dumps(c)}\n\n" for c in chunks)]
    return httpx.Response(200, text="".join(lines) + ("data: [DONE]\n\n" if done else ""))


def piece(finish: str | None = None, **delta: Any) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def usage(read: int, written: int, cached: int = 0) -> dict[str, Any]:
    details = {"cached_tokens": cached}
    counts = {"prompt_tokens": read, "completion_tokens": written, "prompt_tokens_details": details}
    return {"choices": [], "usage": counts}


def text(*pieces: str) -> httpx.Response:
    return stream(*(piece(content=p) for p in pieces), piece("stop"), usage(20, 5, 8))


def call(name: str, arguments: str = "{}", **more: Any) -> dict[str, Any]:
    return {"index": 0, "id": "c1", "function": {"name": name, "arguments": arguments}, **more}


def backup(server: Server, provider: Provider = GEMINI) -> OpenAICompatibleModel:
    http = httpx.Client(transport=httpx.MockTransport(server))
    return OpenAICompatibleModel(provider, "cle-factice", http=http)


def chat(model: LanguageModel, on_text: Callable[[str], None] | None = None) -> ChatTurn:
    return run_chat(model, Tools(), QUESTION, max_steps=4, on_text=on_text)  # type: ignore[arg-type]


def ask(server: Server, provider: Provider = GEMINI, **options: Any) -> Any:
    request = {"system": "S", "messages": QUESTION, "tools": [TOOL], "effort": "medium", **options}
    return backup(server, provider).complete(Request(**request))


# Métier isolé ------------------------------
def test_only_the_adapters_know_the_providers() -> None:
    names = ("import anthropic", "from anthropic", "httpx2", "generativelanguage", "openrouter.ai")
    found = {
        str(path.relative_to(SOURCES))
        for path in SOURCES.rglob("*.py")
        if any(name in path.read_text(encoding="utf-8") for name in names)
    }
    assert found == {"llm/anthropic.py", "llm/providers.py"}


# Adaptateur ------------------------------
def test_a_whole_conversation_with_a_tool() -> None:
    server = Server(
        stream(
            piece(content="Je regarde."),
            piece("tool_calls", tool_calls=[call("list_orders", extra_content=SIGNED)]),
            usage(30, 4),
        ),
        text("Tout ", "est prêt."),
    )
    seen: list[str] = []
    turn = chat(backup(server), seen.append)
    assert turn.answer == "Tout est prêt." and turn.outage is None
    assert seen == ["Je regarde.", "Tout ", "Tout est prêt."]
    assert turn.tools == ["list_orders"] and turn.model == GEMINI.model
    assert (turn.input_tokens, turn.output_tokens, turn.cache_read_tokens) == (42, 9, 8)

    first, second = server.body(0), server.body(1)
    assert server.requests[0].headers["authorization"] == "Bearer cle-factice"
    assert first["model"] == GEMINI.model and first["reasoning_effort"] == "medium"
    assert first["messages"][0]["role"] == "system" and first["messages"][1] == QUESTION[0]
    function = first["tools"][0]["function"]
    assert first["tools"][0]["type"] == "function" and function["parameters"]["type"] == "object"
    asked, answered = second["messages"][2:]
    # La signature de Gemini lui revient telle quelle, sinon il refuse la suite.
    assert asked["tool_calls"][0]["extra_content"] == SIGNED
    assert asked["tool_calls"][0]["function"] == {"name": "list_orders", "arguments": "{}"}
    assert answered == {"role": "tool", "tool_call_id": "c1", "content": "[]"}


def test_arguments_in_pieces_and_two_calls_at_once() -> None:
    server = Server(
        stream(
            piece(tool_calls=[call("find_skus", '{"article')]),
            piece(tool_calls=[{"index": 0, "function": {"arguments": '_id": 1}'}}]),
            piece(tool_calls=[{**call("list_orders"), "index": 1, "id": "c2"}]),
            piece("tool_calls"),
        )
    )
    reply = ask(server)
    assert [(b["id"], b["name"], b["input"]) for b in reply.content] == [
        ("c1", "find_skus", {"article_id": 1}),
        ("c2", "list_orders", {}),
    ]
    assert reply.stop == "tool_use"


@pytest.mark.parametrize("indexes", [(0, 0), (None, None)])
def test_two_calls_without_their_own_number(indexes: tuple[int | None, int | None]) -> None:
    calls = [
        {**call("list_orders"), "id": f"c{i}", "index": index} for i, index in enumerate(indexes)
    ]
    reply = ask(Server(stream(piece("stop", tool_calls=calls))))
    assert [b["id"] for b in reply.content] == ["c0", "c1"] and reply.stop == "tool_use"


def test_unreadable_arguments_go_to_the_tool_which_refuses_them() -> None:
    reply = ask(Server(stream(piece("stop", tool_calls=[call("find_skus", "{oups")]))))
    assert reply.content[0]["input"] == {"illisible": "{oups"}


def test_tool_error_is_said() -> None:
    result = {"type": "tool_result", "tool_use_id": "t", "content": "Non.", "is_error": True}
    server = Server(text("Bien."))
    ask(server, messages=[*QUESTION, {"role": "user", "content": [result]}])
    assert server.body()["messages"][-1]["content"] == "ERREUR : Non."


@pytest.mark.parametrize(
    ("finish", "stop"), [("length", "max_tokens"), ("content_filter", "refusal")]
)
def test_incomplete_and_refused_answers(finish: str, stop: str) -> None:
    assert ask(Server(stream(piece(finish, content="Tou")))).stop == stop


def _error(status: int, message: str = "x") -> httpx.Response:
    return httpx.Response(status, json=[{"error": {"code": status, "message": message}}])


@pytest.mark.parametrize(
    ("answer", "cause"),
    [
        (_error(401), "key_refused"),
        (_error(400, "API key not valid. Please pass a valid API key."), "key_refused"),
        (_error(402), "no_credit"),
        (_error(429), "busy"),
        (httpx.Response(503, text="<html>"), "busy"),
        (_error(404, "no such model"), "other"),
        (httpx.ConnectError("x"), "offline"),
        (stream(piece(content="Tou"), done=False), "busy"),  # coupée en route
        (stream({"error": {"code": 502, "message": "x"}}), "busy"),
        (httpx.Response(200, text="data: {oups\n\n"), "other"),
    ],
)
def test_each_failure_has_its_cause(answer: httpx.Response | Exception, cause: str) -> None:
    with pytest.raises(ModelError) as caught:
        ask(Server(answer))
    assert caught.value.cause == cause
    assert "cle-factice" not in caught.value.detail


# Relais ------------------------------
@pytest.mark.parametrize("failure", [connection_error, credit_error])
def test_a_backup_answers_when_claude_does_not(failure: Callable[[], Exception]) -> None:
    turn = chat(FallbackModel([FakeClient(failure()), backup(Server(text("Oui.")))]))
    assert turn.answer == "Oui." and turn.outage is None and turn.model == GEMINI.model
    (before,) = turn.fallbacks
    assert before.model == "claude-sonnet-5-5" and before.cause in {"offline", "no_credit"}


def test_claude_answers_alone_when_it_can() -> None:
    server = Server()
    good = Response(content=[{"type": "text", "text": "Oui."}], stop_reason="end_turn")
    turn = chat(FallbackModel([FakeClient(good), backup(server)]))
    assert turn.model == "claude-sonnet-5-5" and turn.fallbacks == [] and server.requests == []


def test_relay_in_the_middle_keeps_the_conversation_and_does_not_go_back() -> None:
    thinking = {"type": "thinking", "thinking": "…", "signature": "s"}
    claude = FakeClient(
        Response(content=[thinking, tool_use("list_orders")]), connection_error()
    )  # un troisième appel à Claude échouerait : rien d'autre n'est écrit
    server = Server(
        stream(piece("tool_calls", tool_calls=[call("list_cards")])),
        text("Oui."),
    )
    turn = chat(FallbackModel([claude, backup(server)]))
    assert turn.answer == "Oui." and turn.tools == ["list_orders", "list_cards"]
    assert [c["model"] for c in turn.calls] == ["claude-sonnet-5-5", GEMINI.model, GEMINI.model]
    assert len(turn.fallbacks) == 1
    asked = server.body(0)["messages"][2]
    assert "thinking" not in json.dumps(asked)
    # Un appel d'outil que Gemini n'a pas signé porte la valeur prévue pour ce cas.
    assert asked["tool_calls"][0]["extra_content"] == GEMINI.unsigned_call


def test_a_signature_is_never_sent_to_another_provider() -> None:
    gemini = Server(
        stream(piece("tool_calls", tool_calls=[call("list_orders", extra_content=SIGNED)])),
        _error(429),
    )
    other = Server(text("Oui."))
    turn = chat(FallbackModel([backup(gemini), backup(other, OPENROUTER)]))
    assert turn.answer == "Oui." and "extra_content" not in json.dumps(other.body())


def test_nobody_answers_the_cause_shown_is_the_one_of_claude() -> None:
    turn = chat(FallbackModel([FakeClient(credit_error()), backup(Server(_error(429)))]))
    assert turn.answer is None and turn.outage == "no_credit"
    assert "credit" in (turn.outage_detail or "") and "429" in (turn.outage_detail or "")


def test_the_cause_stays_the_one_of_claude_when_the_backup_stops_later() -> None:
    server = Server(stream(piece(tool_calls=[call("list_orders")]), piece("stop")), _error(429))
    turn = chat(FallbackModel([FakeClient(credit_error()), backup(server)]))
    assert turn.tools == ["list_orders"] and turn.outage == "no_credit"


def test_a_refusal_is_an_answer_not_a_failure() -> None:
    server = Server()
    refusal = Response(content=[], stop_reason="refusal")
    assert chat(FallbackModel([FakeClient(refusal), backup(server)])).outage == "refusal"
    assert server.requests == []


# Réglages ------------------------------
def _keys(monkeypatch: pytest.MonkeyPatch, **keys: str) -> None:
    for name, value in keys.items():
        monkeypatch.setenv(name, value)


def test_no_backup_without_its_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys(monkeypatch, ANTHROPIC_API_KEY="factice", GEMINI_API_KEY="autre-usage")
    model = default_model()
    assert isinstance(model, AnthropicModel)
    assert model.sdk.max_retries == 2  # type: ignore[attr-defined]


def test_backups_come_after_claude_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys(
        monkeypatch,
        ANTHROPIC_API_KEY="factice",
        ATELIER_GEMINI_API_KEY="factice",
        ATELIER_OPENROUTER_API_KEY="factice",
        ATELIER_OPENROUTER_MODEL="autre/modele:free",
    )
    model = default_model()
    assert isinstance(model, FallbackModel)
    names = [load_settings().agent_model, GEMINI.model, "autre/modele:free"]
    assert [m.name for m in model.models] == names


def test_a_backup_works_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys(monkeypatch, ATELIER_GEMINI_API_KEY="factice")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert default_model().name == GEMINI.model


@pytest.mark.parametrize("provider", BACKUPS.values(), ids=BACKUPS)
def test_backups_are_free_and_documented(provider: Provider) -> None:
    assert cost(provider.model, 1000, 1000) == 0
    example = (SOURCES.parent.parent / ".env.example").read_text(encoding="utf-8")
    assert f"\n{key_name(provider)}=\n" in example


# Écran et eval ------------------------------
def test_owner_gets_the_answer_and_sees_which_model(
    client: TestClient, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = [FakeClient(credit_error()), backup(Server(text("Rien en cours.")))]
    script.__class__ = type(
        "Relay", (script.__class__,), {"__call__": lambda _: FallbackModel(models)}
    )
    send(client, "Où en est-on ?")
    page = client.get("/assistant").text
    assert "Rien en cours." in page and GEMINI.model in page
    assert translate("fr", "chat.outage.no_credit") not in page
    with client.app_state.session_factory() as s:  # type: ignore[attr-defined]
        payload = s.query(Event).filter_by(kind="chat.turn").one().payload
    assert payload["model"] == GEMINI.model
    assert payload["fallbacks"][0]["cause"] == "no_credit"


def test_eval_of_a_backup_needs_its_key(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        eval_main(["--secours", "gemini", "--cas", "absente"])
    assert "ATELIER_GEMINI_API_KEY" in capsys.readouterr().err


def test_eval_spaces_the_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    monkeypatch.setattr("tools.eval.pace.time.sleep", waits.append)
    monkeypatch.setattr("tools.eval.pace.time.monotonic", lambda: 100.0)
    paced = PacedModel(backup(Server(text("a"), text("b"))), per_minute=15)
    request = Request(system="S", messages=QUESTION, tools=[], effort="medium")
    paced.complete(request)
    paced.complete(request)
    assert waits == [0.0, 4.0]
