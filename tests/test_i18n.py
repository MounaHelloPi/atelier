"""Catalogue de traduction : relu quand le fichier change, sans redémarrer le serveur."""

import json
import os
from pathlib import Path
from typing import get_args

import pytest

from atelier import i18n
from atelier.planning.schemas import ViolationCode


def _write(path: Path, texts: dict[str, str], modified_ns: int) -> None:
    path.write_text(json.dumps(texts), "utf-8")
    # Date posée à la main : deux écritures très proches peuvent porter la même.
    os.utime(path, ns=(modified_ns, modified_ns))


def test_new_text_is_found_without_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    catalog = tmp_path / "fr.json"
    _write(catalog, {"a": "Un"}, 1_000_000_000)
    assert i18n.translate("fr", "a") == "Un"
    with pytest.raises(i18n.MissingTranslationError):
        i18n.translate("fr", "b")

    _write(catalog, {"a": "Premier", "b": "Deux"}, 2_000_000_000)
    assert i18n.translate("fr", "a") == "Premier"
    assert i18n.translate("fr", "b") == "Deux"


def test_unchanged_catalog_is_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    _write(tmp_path / "fr.json", {"a": "Un"}, 1_000_000_000)
    assert i18n.load_catalog("fr") is i18n.load_catalog("fr")


def test_every_plan_refusal_has_a_sentence_for_the_screen() -> None:
    codes = get_args(ViolationCode)
    assert codes
    for code in codes:
        i18n.translate("fr", f"plan.refusal.{code}", work="Coupe", worker="Amel")
