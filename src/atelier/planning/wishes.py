"""Demandes faites en refusant un plan (ADR 0050), dites en mots : écran du plan et assistant."""

from collections.abc import Callable

from atelier.i18n import translate
from atelier.planning.schemas import Wishes


def _lines(prefix: str, wishes: Wishes, name: Callable[[str], str], locale: str) -> list[str]:
    def t(key: str, **params: object) -> str:
        return translate(locale, f"{prefix}.{key}", **params)

    return [
        *(t("order", order=order_id) for order_id in wishes.first_orders),
        *(t("worker", worker=name(code)) for code in wishes.spared_workers),
        *([t("same_worker")] if wishes.same_worker else []),
    ]


def wish_lines(wishes: Wishes, name: Callable[[str], str], locale: str) -> list[str]:
    """Les demandes suivies par le plan. `name` : comment désigner une ouvrière par son code."""
    return _lines("plan.wishes", wishes, name, locale)


def why_same(wishes: Wishes, name: Callable[[str], str], locale: str) -> str:
    """Pourquoi le code redonne le plan refusé, une phrase par demande suivie."""
    lines = _lines("plan.same", wishes, name, locale)
    return " ".join(lines) or translate(locale, "plan.same.none")
