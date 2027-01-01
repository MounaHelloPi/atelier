"""Adaptateur des API au format « Chat Completions » d'OpenAI (ADR 0063).

Ce format est parlé par la plupart des fournisseurs : en ajouter un, c'est ajouter une fiche
`Provider` dans `providers.py`, sans autre code. Appel HTTP direct, sans SDK de plus.
"""

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from atelier.llm.port import (
    Cause,
    Failure,
    ModelError,
    OnText,
    Reply,
    Request,
    Stop,
    Usage,
    error_detail,
)


@dataclass(frozen=True)
class Provider:
    """Fiche d'un fournisseur : son adresse et ses particularités."""

    id: str
    name: str  # à l'écran
    key_url: str  # page où créer la clé
    base_url: str
    model: str  # modèle par défaut, gratuit
    per_minute: int  # appels par minute de l'offre gratuite, pour espacer ceux de l'eval
    # Autres modèles gratuits de la même clé, proposés dans « Paramètres » (ADR 0069).
    others: tuple[str, ...] = ()
    # Modèles qui acceptent nos niveaux d'effort. Un autre garde son réglage par défaut : un
    # niveau inconnu ferait refuser la demande.
    effort_models: tuple[str, ...] = ()
    # Joint au premier appel d'outil d'une étape écrite par un autre modèle, si ce fournisseur
    # refuse une étape qu'il n'a pas signée.
    unsigned_call: dict[str, Any] | None = None


class _ServiceError(Exception):
    def __init__(self, status: int | None, message: str) -> None:
        super().__init__(f"{status or 'réponse'} : {message}")
        self.status, self.message = status, message


def _cause(error: Exception) -> Cause:
    if isinstance(error, httpx.TransportError):
        return "offline"
    if not isinstance(error, _ServiceError):
        return "other"
    # Gemini répond 400, pas 401, à une clé fausse.
    if error.status in (401, 403) or "api key" in error.message.lower():
        return "key_refused"
    if error.status == 402:
        return "no_credit"
    # 429 : aussi le quota gratuit du jour. Sans code : réponse coupée en route.
    if error.status is None or error.status in (408, 429) or error.status >= 500:
        return "busy"
    return "other"


def _message_of(body: Any) -> str:
    """Le message d'erreur ; Gemini met parfois l'erreur dans une liste."""
    if isinstance(body, list) and body:
        body = body[0]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error or body)


def _tool(tool: dict[str, Any]) -> dict[str, Any]:
    """Sans `strict`, que tous n'acceptent pas : Pydantic vérifie chaque entrée de toute façon."""
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool["description"],
            "parameters": tool["input_schema"],
        },
    }


def _user_messages(content: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Un message `tool` par résultat ; ce format n'a pas de champ « erreur »."""
    for block in content:
        if block["type"] == "tool_result":
            text = f"ERREUR : {block['content']}" if block.get("is_error") else block["content"]
            yield {"role": "tool", "tool_call_id": block["tool_use_id"], "content": text}
        elif block["type"] == "text":
            yield {"role": "user", "content": block["text"]}


@dataclass
class _Call:
    id: str = ""
    name: str = ""
    arguments: str = ""
    extra: dict[str, Any] | None = None


@dataclass
class _Answer:
    """Réponse assemblée morceau par morceau."""

    text: str = ""
    calls: dict[Any, _Call] = field(default_factory=dict)
    finish: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)

    def add(self, chunk: dict[str, Any]) -> str:
        """Ajoute un morceau ; rend son texte."""
        if chunk.get("error"):
            code = chunk["error"].get("code") if isinstance(chunk["error"], dict) else None
            raise _ServiceError(code if isinstance(code, int) else None, _message_of(chunk))
        self.usage = chunk.get("usage") or self.usage
        if not chunk.get("choices"):
            return ""
        choice = chunk["choices"][0]
        self.finish = choice.get("finish_reason") or self.finish
        delta = choice.get("delta") or {}
        for part in delta.get("tool_calls") or ():
            # Sans numéro : un appel complet par morceau.
            key = part["index"] if part.get("index") is not None else f"sans-{len(self.calls)}"
            call = self.calls.get(key)
            if call is not None and part.get("id") and call.id and part["id"] != call.id:
                # Deux appels en parallèle annoncés sous le même numéro.
                key, call = part["id"], None
            if call is None:
                call = self.calls.setdefault(key, _Call())
            function = part.get("function") or {}
            call.id = part.get("id") or call.id
            call.name = function.get("name") or call.name
            call.arguments += function.get("arguments") or ""
            call.extra = part.get("extra_content") or call.extra
        text = delta.get("content") or ""
        self.text += text
        return text


def _arguments(text: str) -> dict[str, Any]:
    """Une entrée illisible part telle quelle à l'outil, qui la refuse et le dit au modèle."""
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {"illisible": text}
    return value if isinstance(value, dict) else {"illisible": text}


_STOPS: dict[str, Stop] = {"length": "max_tokens", "content_filter": "refusal"}


class OpenAICompatibleModel:
    def __init__(
        self,
        provider: Provider,
        api_key: str,
        model: str | None = None,
        *,
        http: httpx.Client | None = None,
    ) -> None:
        self.provider, self.name = provider, model or provider.model
        self._key = api_key
        self._http = http

    def complete(self, request: Request, on_text: OnText | None = None) -> Reply:
        answer = _Answer()
        try:
            for chunk in self._chunks(self._body(request), request.timeout):
                if answer.add(chunk) and on_text is not None:
                    on_text(answer.text)
            if answer.finish is None:
                raise _ServiceError(None, "réponse coupée")
        except (httpx.HTTPError, _ServiceError, ValueError) as error:
            failure = Failure(self.name, _cause(error), error_detail(error))
            raise ModelError([failure]) from error
        return self._reply(answer)

    def _chunks(self, body: dict[str, Any], timeout: float | None) -> Iterator[dict[str, Any]]:
        http = self._http or httpx.Client()
        try:
            with http.stream(
                "POST",
                f"{self.provider.base_url}/chat/completions",
                json=body,
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=timeout or 600.0,
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    try:
                        message = _message_of(response.json())
                    except ValueError:
                        message = response.text
                    raise _ServiceError(response.status_code, message)
                for line in response.iter_lines():
                    # Le reste : lignes vides et commentaires qui gardent la connexion ouverte.
                    data = line.removeprefix("data:").strip() if line.startswith("data:") else ""
                    if data == "[DONE]":
                        return
                    if data:
                        yield json.loads(data)
        finally:
            if self._http is None:
                http.close()

    def _body(self, request: Request) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": request.system}]
        for message in request.messages:
            content = message["content"]
            if isinstance(content, str):
                messages.append({"role": message["role"], "content": content})
            elif message["role"] == "assistant":
                messages.append(self._assistant(content))
            else:
                messages += _user_messages(content)
        body: dict[str, Any] = {
            "model": self.name,
            "messages": messages,
            "tools": [_tool(t) for t in request.tools],
            "tool_choice": "auto",
            "max_tokens": request.max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.name in self.provider.effort_models:
            body["reasoning_effort"] = request.effort
        return body

    def _assistant(self, content: list[dict[str, Any]]) -> dict[str, Any]:
        """Une étape passée, peut-être écrite par un autre modèle : son texte et ses appels
        d'outils seulement, jamais sa réflexion, que seul son auteur peut relire."""
        text = "\n".join(b["text"] for b in content if b["type"] == "text")
        calls: list[dict[str, Any]] = []
        for block in content:
            if block["type"] != "tool_use":
                continue
            arguments = json.dumps(block["input"], ensure_ascii=False)
            call: dict[str, Any] = {
                "id": block["id"],
                "type": "function",
                "function": {"name": block["name"], "arguments": arguments},
            }
            extra = block.get("provider_data", {}).get(self.provider.id)
            if extra is None and not calls:
                extra = self.provider.unsigned_call
            if extra is not None:
                call["extra_content"] = extra
            calls.append(call)
        message: dict[str, Any] = {"role": "assistant", "content": text}
        if calls:
            message["tool_calls"] = calls
        return message

    def _reply(self, answer: _Answer) -> Reply:
        content: list[dict[str, Any]] = []
        if answer.text:
            content.append({"type": "text", "text": answer.text})
        for call in answer.calls.values():
            block: dict[str, Any] = {
                "type": "tool_use",
                "id": call.id or f"call_{uuid.uuid4().hex[:12]}",
                "name": call.name,
                "input": _arguments(call.arguments),
            }
            if call.extra is not None:
                # À rendre tel quel au même fournisseur (signature de Gemini).
                block["provider_data"] = {self.provider.id: call.extra}
            content.append(block)
        cached = (answer.usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        stop = _STOPS.get(answer.finish or "", "tool_use" if answer.calls else "end")
        return Reply(
            content=content,
            stop=stop,
            usage=Usage(
                input_tokens=(answer.usage.get("prompt_tokens") or 0) - cached,
                output_tokens=answer.usage.get("completion_tokens") or 0,
                cache_read_tokens=cached,
            ),
            model=self.name,
        )
