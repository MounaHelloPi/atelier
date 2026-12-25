"""Clé du modèle (ADR 0033) : variable du processus, sinon celle du compte Windows.

Aucun test ne lit la vraie clé : `conftest.py` met la variable vide, et le lecteur du compte
Windows est remplacé par une valeur factice."""

import os

import pytest

from atelier import config
from atelier.llm.anthropic import AnthropicModel
from atelier.llm.providers import default_model, main_model

FAKE = "cle-factice-de-test"


def test_tests_never_see_a_real_key() -> None:
    assert os.environ["ANTHROPIC_API_KEY"] == ""
    assert config.model_api_key() is None


def test_process_variable_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE)
    monkeypatch.setattr(config, "_windows_user_variable", lambda name: "autre")
    assert config.model_api_key() == FAKE


def test_empty_variable_means_no_agent_on_purpose(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_windows_user_variable", lambda name: FAKE)
    assert config.model_api_key() is None


def test_windows_account_variable_when_the_process_has_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setattr(config, "_windows_user_variable", lambda name: f"  {FAKE}\n")
    assert config.model_api_key() == FAKE
    model = default_model()  # aucun appel réseau à la création
    assert isinstance(model, AnthropicModel)
    assert model.sdk.api_key == FAKE  # type: ignore[attr-defined]


def test_no_key_anywhere_keeps_the_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(config, "_windows_user_variable", lambda name: None)
    with pytest.raises(RuntimeError):
        default_model()


def test_eval_uses_the_same_key_lookup() -> None:
    import inspect

    from tools.eval.__main__ import main

    assert inspect.signature(main).parameters["client_factory"].default is main_model
