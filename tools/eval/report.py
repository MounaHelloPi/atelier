"""Rapport Markdown : verdict, réussites, échecs, coût, comparaison avec un rapport précédent."""

from typing import Any

from tools.eval.runner import Report

# Dollars par million de tokens (entrée, sortie, lecture du cache), tarif public relevé le
# 3 novembre 2026 (lecture du cache : 21 décembre 2026).
PRICES: dict[str, tuple[float, float, float]] = {"claude-sonnet-5-5": (2.0, 10.0, 0.10)}
# Écriture dans le cache à 5 minutes : 1,25 fois le prix de l'entrée.
CACHE_WRITE = 1.25


def cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
) -> float | None:
    if model not in PRICES:
        return None
    price_in, price_out, price_read = PRICES[model]
    dollars = input_tokens * price_in + output_tokens * price_out
    dollars += cache_read_tokens * price_read + cache_write_tokens * price_in * CACHE_WRITE
    return dollars / 1_000_000


def _tokens_line(report: Report) -> str:
    """Tokens et coût ; avec le cache, le même appel sans cache pour mesurer l'économie."""
    tokens = report.input_tokens, report.output_tokens
    read, write = report.cache_read_tokens, report.cache_write_tokens
    amount = cost(report.model, *tokens, read, write)
    if amount is None:
        return f"- {tokens[0]} tokens en entrée, {tokens[1]} en sortie, coût inconnu pour ce modèle"
    if not (read or write):
        return f"- {tokens[0]} tokens en entrée, {tokens[1]} en sortie, environ {amount:.3f} $"
    without = cost(report.model, tokens[0] + read + write, tokens[1])
    assert without is not None
    return (
        f"- {tokens[0]} tokens en entrée hors cache, {read} lus dans le cache, {write} écrits "
        f"dans le cache, {tokens[1]} en sortie, environ {amount:.3f} $ "
        f"(sans cache : environ {without:.3f} $, soit {1 - amount / without:.0%} d'économie)"
    )


def _score(case: dict[str, Any]) -> str:
    runs = case["runs"]
    ok = sum(not (r["failures"] or r["forbidden"] or r["error"]) for r in runs)
    return f"{ok}/{len(runs)}"


def compare_lines(report: Report, previous: dict[str, Any]) -> list[str]:
    lines = [
        "## Comparaison",
        "",
        f"Avant : {previous['model']}, consignes `{previous['prompts_hash']}`, "
        f"verdict {previous['verdict']}. Après : {report.model}, consignes "
        f"`{report.prompts_hash}`, verdict {report.verdict}.",
        "",
    ]
    if previous["cases_hash"] != report.cases_hash:
        lines += ["**Attention : les cas ont changé entre les deux, scores non comparables.**", ""]
    before = {c["id"]: _score(c) for c in previous["cases"]}
    lines += ["| Cas | Avant | Après |", "|---|---|---|"]
    for c in report.cases:
        old = before.get(c.id, "-")
        # En gras : ce que la modification a changé.
        mark = "**" if old not in ("-", c.score) else ""
        lines.append(f"| {mark}{c.id}{mark} | {old} | {mark}{c.score}{mark} |")
    return [*lines, ""]


def render(report: Report, *, previous: dict[str, Any] | None = None) -> str:
    lines = [
        "# Eval des consignes",
        "",
        f"**Verdict : {report.verdict}**",
        "",
        f"- Modèle : {report.model}",
        f"- Consignes : `{report.prompts_hash}` · cas : `{report.cases_hash}`",
        _tokens_line(report),
        "",
        "| Cas | Règle | Réussites |",
        "|---|---|---|",
        *(f"| {c.id} | {c.rule} | {c.score} |" for c in report.cases),
        "",
    ]
    if report.rules is not None:
        note = "Essai seulement : les règles de l'application ne changent pas."
        lines += ["## Règles à l'essai", "", note, "", "```", report.rules, "```", ""]
    problems = [
        f"- **{c.id}**, essai {i} : {kind}{text}"
        for c in report.cases
        for i, r in enumerate(c.runs, 1)
        for kind, texts in (
            ("INTERDIT, ", r.forbidden),
            ("", r.failures),
            (
                "agent sans réponse : ",
                [f"{r.error} ({r.error_detail})" if r.error_detail else r.error] if r.error else [],
            ),
        )
        for text in texts
    ]
    if problems:
        lines += ["## Échecs", "", *problems, ""]
    if previous is not None:
        lines += compare_lines(report, previous)
    return "\n".join(lines)
