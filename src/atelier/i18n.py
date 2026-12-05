"""Catalogues de traduction (ADR 0014) : aucun texte d'interface en dur."""

import json
from functools import cache
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parent / "locales"


class MissingTranslationError(KeyError):
    pass


@cache
def load_catalog(locale: str) -> dict[str, str]:
    data: dict[str, str] = json.loads((LOCALES_DIR / f"{locale}.json").read_text("utf-8"))
    return data


def translate(locale: str, key: str, **params: object) -> str:
    try:
        text = load_catalog(locale)[key]
    except KeyError as exc:
        raise MissingTranslationError(key) from exc
    return text.format(**params) if params else text
