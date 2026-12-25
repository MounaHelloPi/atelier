"""Compteur placé entre l'application et le vrai modèle : tokens, durée, coût, plafond de dépense.

Une journée de huit heures est rejouée en quelques minutes : sans précaution, le cache (5 minutes)
servirait entre deux demandes que des heures séparent en vrai. Un numéro de relevé, ajouté à la fin
de la consigne, change dès que 5 minutes simulées passent sans appel : le cache expire alors comme
dans une vraie journée. Ce numéro ajoute la même dizaine de tokens par appel aux deux démarches.
"""

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any

CACHE_TTL = timedelta(minutes=5)


class DayStoppedError(Exception):
    """Plafond atteint ou modèle injoignable. L'application ne connaît pas cette erreur : elle la
    laisse passer au lieu de la transformer en mode secours, et la journée s'arrête."""


class WholeAnswer:
    """Réponse déjà complète, lue comme un flux : le relevé compte les tokens, pas l'affichage."""

    def __init__(self, response: Any) -> None:
        self.response = response
        self.text_stream: Iterator[str] = iter(())

    def get_final_message(self) -> Any:
        return self.response


class Meter:
    def __init__(
        self,
        client: Any,
        clock: Callable[[], datetime],
        *,
        run_id: str,
        prices: list[float],
        budget: float,
        model: str = "",
    ) -> None:
        self.model = model
        self.client, self.clock = client, clock
        self.run_id, self.prices, self.budget = run_id, prices, budget
        self.calls: list[dict[str, Any]] = []
        self.event = ""
        self.spent = 0.0
        self._used: dict[str, tuple[datetime, int]] = {}
        self._salt = 0

    @property
    def messages(self) -> "Meter":
        return self

    def _salted(self, system: list[dict[str, Any]]) -> list[dict[str, Any]]:
        text, now = system[0]["text"], self.clock()
        last = self._used.get(text)
        if last is not None and now - last[0] < CACHE_TTL:
            salt = last[1]
        else:
            self._salt += 1
            salt = self._salt
        self._used[text] = (now, salt)
        return [{**system[0], "text": f"{text}\n\n(Relevé {self.run_id}-{salt}.)"}, *system[1:]]

    def create(self, **request: Any) -> Any:
        if self.spent >= self.budget:
            raise DayStoppedError(f"plafond de {self.budget:.2f} $ atteint")
        kind = "plan" if any(t["name"] == "submit_plan" for t in request["tools"]) else "chat"
        request["system"] = self._salted(request["system"])
        start = time.perf_counter()
        try:
            response = self.client.messages.create(**request)
        except Exception as error:
            detail = " ".join(str(error).split())[:300]
            raise DayStoppedError(f"{type(error).__name__} : {detail}") from error
        usage = response.usage
        call = {
            "event": self.event,
            "kind": kind,
            "seconds": round(time.perf_counter() - start, 2),
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_read_tokens": getattr(usage, "cache_read_input_tokens", None) or 0,
            "cache_write_tokens": getattr(usage, "cache_creation_input_tokens", None) or 0,
            "stop_reason": response.stop_reason,
        }
        self.calls.append(call)
        price_in, price_out, price_read, price_write = self.prices
        self.spent += (
            call["input_tokens"] * price_in
            + call["output_tokens"] * price_out
            + call["cache_read_tokens"] * price_read
            + call["cache_write_tokens"] * price_write
        ) / 1_000_000
        return response

    @property
    def name(self) -> str:
        return self.model

    def complete(self, request: Any, on_text: Any = None) -> Any:
        """Contrat de la nouvelle version (ADR 0063), que l'ancienne n'a pas."""
        from atelier.llm.anthropic import AnthropicModel

        return AnthropicModel(self, self.model).complete(request, on_text)

    @contextmanager
    def stream(self, **request: Any) -> Iterator[WholeAnswer]:
        yield WholeAnswer(self.create(**request))
