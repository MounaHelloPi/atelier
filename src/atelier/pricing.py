"""Tarifs publics d'Anthropic : le seul endroit où ils sont écrits (écran, eval, comparaisons).

Source : https://platform.claude.com/docs/en/about-claude/pricing, relevée à la date `CHECKED_ON`.
Un modèle absent d'ici a un coût inconnu, jamais zéro.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

CHECKED_ON = date(2026, 12, 25)


@dataclass(frozen=True)
class Price:
    """Dollars par million de tokens. `cache_write` : cache de 5 minutes, le seul utilisé ici."""

    input: float
    output: float
    cache_read: float
    cache_write: float


PRICES: dict[str, Price] = {
    "claude-fable-5-2": Price(8, 40, 0.20, 10),
    "claude-opus-5-6": Price(4, 20, 0.20, 5),
    "claude-opus-5-5": Price(4, 20, 0.20, 5),
    "claude-opus-5": Price(5, 25, 0.50, 6.25),
    "claude-sonnet-5-6": Price(2, 10, 0.10, 2.50),
    "claude-sonnet-5-5": Price(2, 10, 0.10, 2.50),
    "claude-sonnet-5": Price(2, 10, 0.20, 2.50),
    "claude-sonnet-4-6": Price(3, 15, 0.30, 3.75),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, 0.125),
    "claude-haiku-4-5": Price(1, 5, 0.10, 1.25),
}
# Ce modèle coûte plus cher dès qu'un appel lit plus de 100 000 tokens, cache compris.
LONG_PROMPT = 100_000
LONG_PRICES: dict[str, Price] = {"claude-haiku-5-5": Price(0.50, 2.50, 0.05, 0.625)}


def price_of(model: str, prompt_tokens: int = 0) -> Price | None:
    """Tarif d'un appel ; un nom daté (`…-20251001`) a le tarif du modèle."""
    name = re.sub(r"-\d{8}$", "", model)
    if prompt_tokens > LONG_PROMPT and name in LONG_PRICES:
        return LONG_PRICES[name]
    return PRICES.get(name)


def cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float | None:
    """Coût estimé d'un appel, en dollars ; None si le tarif du modèle est inconnu."""
    price = price_of(model, input_tokens + cache_read_tokens + cache_write_tokens)
    if price is None:
        return None
    dollars = input_tokens * price.input + output_tokens * price.output
    dollars += cache_read_tokens * price.cache_read + cache_write_tokens * price.cache_write
    return dollars / 1_000_000


def calls_cost(model: str, calls: list[Mapping[str, int]]) -> float | None:
    """Coût estimé de plusieurs appels. Rien de consommé ne coûte rien, quel que soit le modèle."""
    amounts = [cost(model, **call) for call in calls if any(call.values())]
    known = [amount for amount in amounts if amount is not None]
    return sum(known) if len(known) == len(amounts) else None
