"""Rapport Markdown des écarts d'une semaine. Aucun code ni prénom d'ouvrière (ADR 0035)."""

from collections import Counter

from atelier.planning.learning import ChangeKind, ChangeLine, Outcome, WeekReport

OUTCOMES = {
    Outcome.VALIDATED_AS_IS: "validés tels quels",
    Outcome.VALIDATED_CHANGED: "validés après changements",
    Outcome.REJECTED: "refusés par la propriétaire",
    Outcome.INVALIDATED: "devenus invalides (l'atelier a bougé)",
    Outcome.NO_DECISION: "sans suite (remplacés ou encore en attente)",
    Outcome.REFUSED_BY_CHECK: "refusés par le vérificateur",
    Outcome.OUTAGE: "pannes du modèle",
}
KINDS = {
    ChangeKind.OTHER_WORKER: "Carte donnée à une autre ouvrière",
    ChangeKind.NEW_RANK: "Carte déplacée dans la file de la même ouvrière",
    ChangeKind.PLACED: "Carte laissée sans ouvrière par l'agent, placée par la propriétaire",
}


def _card(line: ChangeLine) -> str:
    if line.card_kind == "cutting":
        return "coupe"
    if line.card_kind == "rework":
        return f"retouche {line.operation}" if line.operation else "retouche"
    return line.operation or "?"


def render(report: WeekReport) -> str:
    year, week, _ = report.start.isocalendar()
    out = [
        f"# Écarts entre plan proposé et plan validé, semaine {year}-W{week:02d}",
        "",
        f"Du {report.start:%d/%m/%Y} au {report.end:%d/%m/%Y}. Calculé par le code à partir du "
        "journal ; aucune ouvrière n'est nommée ni comptée.",
        "",
        "## Plans de l'agent",
        "",
    ]
    total = report.outcomes.total()
    if not total:
        return "\n".join([*out, "Aucun plan proposé par l'agent cette semaine.", ""])
    out.append(f"- {total} décisions de l'agent")
    counts = report.outcomes
    out += [f"- {counts[o]} {label}" for o, label in OUTCOMES.items() if counts[o]]
    if report.violations:
        codes = ", ".join(f"`{c}` × {n}" for c, n in sorted(report.violations.items()))
        out += ["", f"Violations trouvées par le vérificateur : {codes}."]
    out += ["", "## Changements de la propriétaire", ""]
    grouped = report.by_kind()
    if not grouped:
        out.append("Aucun changement d'affectation.")
    for kind, label in KINDS.items():
        lines = grouped.get(kind)
        if not lines:
            continue
        cards = Counter(_card(line) for line in lines)
        detail = ", ".join(f"{name} × {n}" for name, n in sorted(cards.items()))
        out += [f"### {label} : {len(lines)}", "", f"- Par opération : {detail}"]
        reasons = Counter(line.reason for line in lines if line.reason)
        without = sum(1 for line in lines if not line.reason)
        for reason, n in reasons.most_common():
            out.append(f"- Motif : « {reason} »" + (f" × {n}" if n > 1 else ""))
        if without:
            out.append(f"- Sans motif : {without}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"
