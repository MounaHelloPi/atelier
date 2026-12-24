"""Rapport Markdown : les deux démarches côte à côte."""

import statistics
from collections.abc import Callable
from typing import Any

from atelier.planning.schemas import CODE_ONLY, Snapshot
from tools.comparaison.day import NEW, OLD
from tools.comparaison.grading import grade_day
from tools.eval.report import cost

TOKENS = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")


def totals(day: dict[str, Any], model: str, kind: str | None = None) -> dict[str, float]:
    calls = [c for c in day["calls"] if kind in (None, c["kind"])]
    t: dict[str, float] = {k: sum(c[k] for c in calls) for k in TOKENS}
    fresh, read, write, out = (int(t[k]) for k in TOKENS)
    waits: dict[str, float] = {}
    for c in calls:
        waits[c["event"]] = waits.get(c["event"], 0) + c["seconds"]
    return {
        **t,
        "calls": len(calls),
        "cost": cost(model, fresh, out, read, write) or 0,
        "cost_without_cache": cost(model, fresh + read + write, out) or 0,
        "seconds": sum(waits.values()),
        "longest": max(waits.values(), default=0),
    }


def _number(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ")


def _cell(values: list[float], show: Callable[[float], str]) -> str:
    """Moyenne des essais ; entre parenthèses, le plus petit et le plus grand s'ils diffèrent."""
    if not values:
        return "-"
    text = show(statistics.mean(values))
    low, high = show(min(values)), show(max(values))
    return text if low == high else f"{text} ({low} à {high})"


def _dollars(value: float) -> str:
    return f"{value:.3f} $"


def _minutes(value: float) -> str:
    return f"{_number(value)} min"


def _morning(data: dict[str, Any]) -> Snapshot:
    """Le matin sans les champs réservés au code, absents de l'ancienne version."""
    cards = [{k: v for k, v in c.items() if k not in CODE_ONLY} for c in data["cards"]]
    return Snapshot.model_validate({**data, "cards": cards})


def render(days: list[dict[str, Any]], *, model: str, scripted: bool, references: list[str]) -> str:
    graded = [(day, grade_day(day)) for day in days]
    by_mode = {m: [(d, g) for d, g in graded if d["mode"] == m] for m in (OLD, NEW)}
    complete = {m: [(d, g) for d, g in rows if not d["error"]] for m, rows in by_mode.items()}

    def row(
        label: str,
        value: Callable[[dict[str, Any], dict[str, Any]], float | None],
        show: Callable[[float], str] = _number,
    ) -> str:
        cells = []
        for mode in (OLD, NEW):
            values = [v for d, g in complete[mode] if (v := value(d, g)) is not None]
            cells.append(_cell(values, show))
        return f"| {label} | {cells[0]} | {cells[1]} |"

    def token(label: str, key: str, show: Callable[[float], str] = _number) -> str:
        return row(label, lambda d, g: totals(d, model)[key], show)

    def share(label: str, key: str, rows: str) -> str:
        cells = []
        for mode in (OLD, NEW):
            good = sum(g[key] for _, g in complete[mode])
            cells.append(f"{good} sur {sum(len(g[rows]) for _, g in complete[mode])}")
        return f"| {label} | {cells[0]} | {cells[1]} |"

    lines = ["# Ancienne et nouvelle démarche sur la même journée", ""]
    if scripted:
        lines += ["**ESSAI À BLANC : modèle simulé, tous les chiffres sont fictifs.**", ""]
    for day in days:
        if day["error"]:
            lines += [f"**Journée « {day['mode']} » incomplète, hors du tableau : {day['error']}**"]
            lines += [""]
    # Lu par le code actuel : les champs que l'ancienne version ne connaît pas ne comptent pas.
    mornings = [_morning(day["morning"]) for day in days]
    if any(m != mornings[0] for m in mornings):
        lines += ["**Attention : les journées ne partent pas du même matin.**", ""]
    lines += [
        f"- Modèle : {model}",
        f"- Essais complets : {len(complete[OLD])} ancienne, {len(complete[NEW])} nouvelle",
        f"- Cartes ouvertes au départ : {len(mornings[0].cards)}",
        "",
        "| Mesure, pour une journée | Ancienne : l'agent planifie | Nouvelle : le code planifie |",
        "|---|---|---|",
        token("Coût avec le cache", "cost", _dollars),
        token("Coût sans cache", "cost_without_cache", _dollars),
        row("dont plans", lambda d, g: totals(d, model, "plan")["cost"], _dollars),
        row("dont conversation", lambda d, g: totals(d, model, "chat")["cost"], _dollars),
        token("Appels au modèle", "calls"),
        token("Tokens en entrée, hors cache", "input_tokens"),
        token("Tokens lus dans le cache", "cache_read_tokens"),
        token("Tokens écrits dans le cache", "cache_write_tokens"),
        token("Tokens en sortie", "output_tokens"),
        token("Attente du modèle, au total", "seconds", lambda v: f"{v:.0f} s"),
        token("Attente la plus longue pour un événement", "longest", lambda v: f"{v:.0f} s"),
        share("Plans suivis sans erreur du vérificateur", "plans_ok", "plans"),
        share("Plans qui respectent urgence puis échéance", "priority_ok", "plans"),
        row("Plans de l'agent refusés avant l'écran", lambda d, g: len(g["refused"])),
        row("Fin estimée du travail urgent (médiane)", lambda d, g: g["urgent_done"], _minutes),
        row("Fin estimée de tout le travail (médiane)", lambda d, g: g["all_done"], _minutes),
        share("Phrases bien traitées", "turns_ok", "turns"),
        row("Gestes de la propriétaire", lambda d, g: sum(d["gestures"].values())),
        row("Cartes finies entre 8 h 10 et 16 h", lambda d, g: d["outcome"]["finished"]),
        row("Cartes finies de la commande urgente", lambda d, g: d["outcome"]["urgent_done"]),
        "",
    ]
    if references:
        lines += ["## Evals déjà payées, pour situer", "", *references, ""]
    problems = []
    for index, (day, g) in enumerate(graded, 1):
        where = f"{day['mode']}, journée {index}"
        for t in g["turns"]:
            problems += [f"- {where}, {t['event']} : {p}" for p in t["problems"]]
        for p in g["plans"]:
            problems += [f"- {where}, {p['event']} : {f}" for f in p["failures"]]
            if p["priority"]:
                problems.append(f"- {where}, {p['event']} : cartes en attente {p['priority']}")
        for a in g["refused"]:
            why = a["error"] or ", ".join(a["violations"])
            problems.append(f"- {where}, {a['event']} : plan de l'agent refusé, {why}")
    if problems:
        lines += ["## Écarts relevés", "", *problems, ""]
    lines += ["## Réponses de l'agent", ""]
    for index, (day, g) in enumerate(graded, 1):
        lines += [f"### Journée {index}, {day['mode']}", ""]
        for t in g["turns"]:
            card = f" [carte : {t['card']['kind']}]" if t["card"] else ""
            answer = " ".join(t["answer"].split())
            lines += [f"- **{t['event']}** « {t['text']} »", f"  - {answer}{card}"]
        lines.append("")
    return "\n".join(lines)
