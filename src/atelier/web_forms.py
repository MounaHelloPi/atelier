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


def field(form: dict[str, list[str]], name: str) -> str:
    return (form.get(name) or [""])[0].strip()
