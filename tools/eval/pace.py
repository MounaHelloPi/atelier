"""Espace les appels : une offre gratuite n'en accepte que quelques-uns par minute (ADR 0063)."""

import time

from atelier.llm.port import LanguageModel, OnText, Reply, Request


class PacedModel:
    def __init__(self, model: LanguageModel, per_minute: int) -> None:
        self.model, self.pause = model, 60 / per_minute
        self._next = 0.0

    @property
    def name(self) -> str:
        return self.model.name

    def complete(self, request: Request, on_text: OnText | None = None) -> Reply:
        time.sleep(max(0.0, self._next - time.monotonic()))
        self._next = time.monotonic() + self.pause
        return self.model.complete(request, on_text)
