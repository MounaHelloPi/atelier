"""Relais : le modèle principal d'abord, puis chaque modèle de secours, dans l'ordre (ADR 0063)."""

import logging
from collections.abc import Sequence
from dataclasses import replace

from atelier.llm.port import Failure, LanguageModel, ModelError, OnText, Reply, Request

logger = logging.getLogger(__name__)


class FallbackModel:
    """Un objet par demande. Une fois le relais pris, la demande se termine avec le même modèle ;
    la demande suivante recommence par le principal. Une réponse refusée ou incomplète est une
    réponse : elle ne passe pas à un autre modèle."""

    def __init__(self, models: Sequence[LanguageModel]) -> None:
        if not models:
            raise ValueError("at least one model")
        self.models = list(models)
        self._current = 0
        self._failures: list[Failure] = []  # de toute la demande, dans l'ordre

    @property
    def name(self) -> str:
        return self.models[0].name

    def complete(self, request: Request, on_text: OnText | None = None) -> Reply:
        known = len(self._failures)
        while True:
            try:
                reply = self.models[self._current].complete(request, on_text)
                return replace(reply, failures=tuple(self._failures[known:]))
            except ModelError as error:
                self._failures += error.failures
                if self._current + 1 == len(self.models):
                    raise ModelError(list(self._failures)) from error
                self._current += 1
                logger.warning(
                    "model %s unavailable (%s), using %s",
                    error.failures[0].model,
                    error.cause,
                    self.models[self._current].name,
                )
