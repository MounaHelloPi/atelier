"""Tarifs d'Anthropic : coût estimé d'un appel."""

import pytest

from atelier.config import load_settings
from atelier.pricing import calls_cost, cost, price_of

M = 1_000_000


def test_each_kind_of_token_has_its_price() -> None:
    model = "claude-sonnet-5-5"
    each = [cost(model, M, 0), cost(model, 0, M), cost(model, 0, 0, M), cost(model, 0, 0, 0, M)]
    assert each == [2.0, 10.0, 0.10, 2.50]


def test_unknown_model_has_no_cost() -> None:
    assert cost("modele-inconnu", 1, 1) is None
    call = {"input_tokens": 1, "output_tokens": 1}
    assert calls_cost("modele-inconnu", [call]) is None
    assert calls_cost("modele-inconnu", []) == 0


def test_dated_name_has_the_price_of_its_model() -> None:
    assert price_of("claude-haiku-4-5-20251001") == price_of("claude-haiku-4-5") is not None


def test_long_prompt_is_judged_call_by_call() -> None:
    short = {"input_tokens": 60_000, "output_tokens": 0}
    assert calls_cost("claude-haiku-5-5", [short, short]) == pytest.approx(0.012)
    assert cost("claude-haiku-5-5", 20_000, 0, 100_000) == pytest.approx(0.015)


def test_default_model_has_a_price(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATELIER_AGENT_MODEL", raising=False)
    assert price_of(load_settings().agent_model) is not None
