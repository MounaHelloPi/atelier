"""Lecture des formulaires HTML avec la bibliothèque standard, commune aux écrans."""

from urllib.parse import parse_qs

from fastapi import Request


class FormError(ValueError):
    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


async def read_form(request: Request) -> dict[str, list[str]]:
    """Formulaire illisible (encodage, format) : traité comme vide, donc refusé avec un message."""
    try:
        return parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    except UnicodeDecodeError:
        return {}


def rows(form: dict[str, list[str]], *names: str) -> list[tuple[str, ...]]:
    columns = [form.get(name, []) for name in names]
    if len({len(c) for c in columns}) > 1:
        raise FormError("form.error.rows")
    return list(zip(*columns, strict=True))


def seconds_from_minutes(raw: str) -> int:
    """Temps saisi en minutes (« 15 », « 1,5 ») -> secondes stockées. ValueError si illisible."""
    minutes = float(raw.strip().replace(",", "."))
    if minutes != minutes or minutes in (float("inf"), float("-inf")):
        raise ValueError(raw)
    return round(minutes * 60)


def duration_text(minutes: int) -> str:
    """« 45 min », « 7 h 30 », « 2 h »."""
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest:02}" if rest else f"{hours} h"


def minutes_text(seconds: float | None) -> str:
    """Secondes stockées -> minutes affichées, virgule décimale, au plus deux décimales."""
    if seconds is None:
        return ""
    text = f"{seconds / 60:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def field(form: dict[str, list[str]], name: str) -> str:
    return (form.get(name) or [""])[0].strip()
