"""Catalogues de traduction (ADR 0014) : aucun texte d'interface en dur."""

import json
from functools import lru_cache
from pathlib import Path

LOCALES_DIR = Path(__file__).resolve().parent / "locales"


class MissingTranslationError(KeyError):
    pass


@lru_cache(maxsize=4)
def _read_catalog(path: Path, _modified_ns: int) -> dict[str, str]:
    data: dict[str, str] = json.loads(path.read_text("utf-8"))
    return data


def load_catalog(locale: str) -> dict[str, str]:
    """Catalogue relu dès que le fichier change, comme les gabarits : `--reload` ne surveille
    que les `.py`, et un gabarit à jour chercherait un texte absent de l'ancien catalogue."""
    path = LOCALES_DIR / f"{locale}.json"
    return _read_catalog(path, path.stat().st_mtime_ns)


def translate(locale: str, key: str, **params: object) -> str:
    try:
        text = load_catalog(locale)[key]
    except KeyError as exc:
        raise MissingTranslationError(key) from exc
    return text.format(**params) if params else text
