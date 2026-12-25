"""Réponse de l'assistant pendant qu'elle s'écrit : gardée en mémoire, jamais enregistrée ici.

Le fil qui appelle le modèle l'écrit ; l'écran la suit par des événements envoyés par le serveur
(`text/event-stream`). Le texte enregistré reste celui de la fin du tour (`record_turn`).
"""

import asyncio
import json
from collections.abc import AsyncIterator

PAUSE_SECONDS = 0.05  # assez court pour que le texte semble continu
START_SECONDS = 10.0  # l'écran s'abonne juste avant que la demande arrive


class LiveAnswer:
    """Un seul texte remplacé d'un coup : pas de verrou entre les deux fils."""

    def __init__(self) -> None:
        self._text: str | None = None  # None : aucune réponse en cours

    def start(self) -> None:
        self._text = ""

    def show(self, text: str) -> None:
        self._text = text

    def stop(self) -> None:
        self._text = None

    async def follow(
        self, *, pause: float = PAUSE_SECONDS, start: float = START_SECONDS
    ) -> AsyncIterator[str]:
        """Un événement par changement, avec tout le texte : un appel d'outil peut le remplacer."""
        waited = 0.0
        while self._text is None:
            if waited >= start:
                return
            await asyncio.sleep(pause)
            waited += pause
        sent = ""
        while (text := self._text) is not None:
            if text != sent:
                sent = text
                yield f"data: {json.dumps(text)}\n\n"
            await asyncio.sleep(pause)
