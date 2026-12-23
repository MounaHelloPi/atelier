"""Heures : stockées en UTC, affichées dans le fuseau de l'atelier (ADR 0020).

En base, toute date-heure est en UTC sans fuseau (`DateTime` naïf). La conversion vers
l'heure de l'atelier ne se fait qu'à l'affichage et pour trouver le jour de l'atelier
(présence du jour). Le fuseau vient de `ATELIER_TIMEZONE`, jamais de l'horloge du poste.

En mode démo seulement (ADR 0030), une horloge simulée remplace celle du poste partout. Quand le
mode se choisit à l'écran (ADR 0044), elle ne vaut que pour les requêtes de la démo.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Africa/Tunis"

_workshop_tz = ZoneInfo(DEFAULT_TIMEZONE)
_simulated: Callable[[], datetime] | None = None
# Horloge de la requête en cours, si elle en a une à elle : (horloge simulée ou None,).
_own_clock: ContextVar[tuple[Callable[[], datetime] | None] | None] = ContextVar(
    "own_clock", default=None
)


def set_workshop_timezone(name: str) -> None:
    """Appelé une fois au démarrage (`create_app`) ; nom IANA invalide = refus de démarrer."""
    global _workshop_tz
    _workshop_tz = ZoneInfo(name)


def simulate(now: Callable[[], datetime] | None) -> None:
    """Installe l'horloge simulée (UTC sans fuseau), ou revient à l'heure réelle avec None."""
    global _simulated
    _simulated = now


@contextmanager
def running_at(now: Callable[[], datetime] | None) -> Iterator[None]:
    """Ce bloc, et lui seul, suit cette horloge simulée ; None : l'heure réelle."""
    token = _own_clock.set((now,))
    try:
        yield
    finally:
        _own_clock.reset(token)


def simulated() -> datetime | None:
    own = _own_clock.get()
    now = _simulated if own is None else own[0]
    return now() if now is not None else None


def utc_now() -> datetime:
    """Maintenant, en UTC sans fuseau, à la seconde près : la forme stockée en base."""
    return simulated() or datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def to_local(at: datetime) -> datetime:
    """Date-heure UTC stockée -> heure de l'atelier, sans fuseau, pour l'affichage."""
    return at.replace(tzinfo=UTC).astimezone(_workshop_tz).replace(tzinfo=None)


def from_local(local: datetime) -> datetime:
    """Heure de l'atelier saisie à l'écran (sans fuseau) -> UTC sans fuseau, pour la base."""
    return local.replace(tzinfo=_workshop_tz).astimezone(UTC).replace(tzinfo=None)


def workshop_day(at: datetime) -> date:
    """Jour de l'atelier d'une date-heure UTC : minuit est celui de l'atelier, pas d'UTC."""
    return to_local(at).date()
