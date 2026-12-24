"""`python -m tools.comparaison.plans` : les mêmes situations planifiées par l'agent et par le code.

Seulement les cas de planification, sans conversation : chaque situation est donnée à l'identique
aux deux démarches, et la même fonction note les deux plans. L'agent planificateur n'a pas changé
depuis le commit `7a0f3e5` (`AGENT_UNCHANGED`, vérifié au lancement et par un test) : il est donc
appelé depuis le code actuel. Mode d'emploi : tools/comparaison/README.md.
"""

import argparse
import hashlib
import json
import statistics
import sys
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from atelier.config import load_settings
from atelier.planning.agent import AGENT_EFFORT, SYSTEM_TEMPLATE, TOOLS, AgentClient, run_agent
from atelier.planning.planner import build_plan
from atelier.planning.rules import parse_rules
from atelier.planning.schemas import PlanProposal, Snapshot
from atelier.planning.service import DEFAULT_RULES
from atelier.web_plan import default_agent_client
from tools.comparaison.day import NEW, OLD
from tools.comparaison.grading import grade_plan
from tools.comparaison.meter import DayStoppedError, Meter
from tools.comparaison.scripted import ScriptedModel
from tools.eval.cases import Case, Expected, load_cases
from tools.eval.grading import grade
from tools.eval.report import CACHE_WRITE, PRICES, cost

ROOT = Path(__file__).resolve().parents[2]
SITUATIONS = Path(__file__).parent / "situations.json"
# Empreinte de la consigne, des outils, de l'effort et des règles du commit `7a0f3e5`.
AGENT_UNCHANGED = "618a0c03dc57"
TOKENS = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")


class Try(BaseModel):
    """Un plan et sa note."""

    case: str
    mode: str
    attempt: int
    problems: list[str]
    urgent_done: int | None = None
    all_done: int | None = None
    seconds: float
    calls: int = 0
    tokens: dict[str, int] = {}
    proposal: dict[str, Any] | None = None


def agent_hash() -> str:
    parts = [SYSTEM_TEMPLATE, TOOLS, AGENT_EFFORT, DEFAULT_RULES]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


def planning_cases() -> tuple[list[Case], list[Case]]:
    """Cas de plan de l'eval, puis quatre moments de la journée chargée, à taille réelle."""
    small = [c for c in load_cases() if c.kind == "plan"]
    full = [
        Case(**data, kind="plan", expected=Expected(), reference={})
        for data in json.loads(SITUATIONS.read_text(encoding="utf-8"))
    ]
    return small, full


def grade_try(case: Case, proposal: PlanProposal) -> tuple[list[str], int | None, int | None]:
    """Note de l'eval, plus deux contrôles qui valent pour toute situation : aucune carte prête
    ne passe après une moins prioritaire dans la même file, et le travail peut finir."""
    assert case.situation is not None
    noted = grade(case, proposal)
    plan = grade_plan(
        {
            "event": case.id,
            "by_agent": True,
            "snapshot": case.situation.model_dump(),
            "proposal": proposal.model_dump(),
        },
        gone=set(),
    )
    problems = noted.forbidden + noted.failures
    if plan["priority"]:
        problems.append(f"cartes prêtes passées après de moins prioritaires : {plan['priority']}")
    if plan["all_done"] is None and proposal.assignments:
        problems.append("le travail ne peut pas finir dans cet ordre")
    return problems, plan["urgent_done"], plan["all_done"]


def by_code(snapshot: Snapshot) -> PlanProposal:
    return build_plan(snapshot, parse_rules(DEFAULT_RULES))


def try_case(case: Case, mode: str, attempt: int, *, meter: Meter, model: str, steps: int) -> Try:
    assert case.situation is not None
    before, start = len(meter.calls), time.perf_counter()
    error = None
    if mode == OLD:
        meter.event = f"{case.id}, essai {attempt}"
        result = run_agent(
            meter, model=model, rules=DEFAULT_RULES, snapshot=case.situation, max_steps=steps
        )
        proposal, error = result.proposal, result.error
    else:
        proposal = by_code(case.situation)
    seconds = time.perf_counter() - start
    calls = meter.calls[before:]
    problems, urgent, everything = [f"pas de plan : {error}"], None, None
    if proposal is not None:
        problems, urgent, everything = grade_try(case, proposal)
    return Try(
        case=case.id,
        mode=mode,
        attempt=attempt,
        problems=problems,
        urgent_done=urgent,
        all_done=everything,
        seconds=seconds,
        calls=len(calls),
        tokens={k: sum(c[k] for c in calls) for k in TOKENS},
        proposal=proposal.model_dump(mode="json") if proposal else None,
    )


def _spread(values: list[float], unit: str) -> str:
    if not values:
        return "-"
    low, high = f"{min(values):.0f}", f"{max(values):.0f}"
    mean = f"{statistics.mean(values):.0f} {unit}"
    return mean if low == high else f"{mean} ({low} à {high})"


def _different(tries: list[Try]) -> int:
    """Nombre de plans différents, sans compter les textes ni l'ordre des lignes."""
    keys = ("card_id", "worker_code", "position")
    return len(
        {
            tuple(sorted(tuple(a[k] for k in keys) for a in t.proposal["assignments"]))
            for t in tries
            if t.proposal
        }
    )


def render(
    tries: list[Try],
    groups: tuple[list[Case], list[Case]],
    *,
    model: str,
    attempts: int,
    scripted: bool,
    error: str | None,
    lost: float,
) -> str:
    """`lost` : dépense d'un essai interrompu, absente des essais notés."""
    small, full = groups

    def of(mode: str, cases: list[Case]) -> list[Try]:
        ids = {c.id for c in cases}
        return [t for t in tries if t.mode == mode and t.case in ids]

    def score(rows: list[Try]) -> str:
        return f"{sum(not t.problems for t in rows)}/{len(rows)}" if rows else "-"

    def dollars(rows: list[Try], *, cached: bool) -> float:
        fresh, read, write, out = (sum(t.tokens.get(k, 0) for t in rows) for k in TOKENS)
        if not cached:
            fresh, read, write = fresh + read + write, 0, 0
        return cost(model, fresh, out, read, write) or 0

    def both(label: str, show: Callable[[list[Try]], str], cases: list[Case]) -> str:
        return f"| {label} | {show(of(OLD, cases))} | {show(of(NEW, cases))} |"

    def table(cases: list[Case], *extra: Callable[[Case], str]) -> list[str]:
        return [
            f"| {c.id} | {c.rule} | {score(of(OLD, [c]))} | {score(of(NEW, [c]))} |"
            + "".join(f" {show(c)} |" for show in extra)
            for c in cases
        ]

    def ends(mode: str, key: str) -> Callable[[Case], str]:
        def show(case: Case) -> str:
            rows = [t for t in of(mode, [case]) if not t.problems]
            return _spread([v for t in rows if (v := getattr(t, key)) is not None], "min")

        return show

    def plans(mode: str) -> Callable[[Case], str]:
        return lambda case: str(_different(of(mode, [case])))

    everything = small + full
    lines = ["# Cas de planification : l'agent ou le code", ""]
    if scripted:
        lines += ["**ESSAI À BLANC : modèle simulé, notes et coûts de l'agent fictifs.**", ""]
    if error:
        lines += [f"**Incomplet, arrêté avant la fin : {error}**", ""]
        if lost:
            lines += [f"- Essai interrompu, payé mais non noté : {lost:.3f} $", ""]
    lines += [
        f"- Modèle de l'ancienne démarche : {model}",
        f"- {len(everything)} situations, {attempts} essai(s) par démarche, mêmes données et même"
        " notation",
        "",
        "| Mesure, tous essais | Ancienne : l'agent planifie | Nouvelle : le code planifie |",
        "|---|---|---|",
        both("Plans réussis", score, everything),
        both("dont petits cas de l'eval", score, small),
        both("dont atelier entier", score, full),
        both("Coût avec le cache", lambda r: f"{dollars(r, cached=True):.3f} $", everything),
        both("Coût sans cache", lambda r: f"{dollars(r, cached=False):.3f} $", everything),
        both(
            "Coût d'un plan de l'atelier entier",
            lambda r: f"{dollars(r, cached=True) / len(r):.3f} $" if r else "-",
            full,
        ),
        both("Appels au modèle", lambda r: str(sum(t.calls for t in r)), everything),
        both(
            "Attente pour un plan de l'atelier entier",
            lambda r: _spread([t.seconds for t in r], "s") if r and r[0].calls else "moins de 1 s",
            full,
        ),
        "",
        "## Petits cas de l'eval",
        "",
        "| Cas | Règle vérifiée | Ancienne | Nouvelle |",
        "|---|---|---|---|",
        *table(small),
        "",
        "## Atelier entier",
        "",
        "Réussi : accepté par le vérificateur, urgence et échéance respectées, travail qui peut"
        " finir. Fins estimées sur les plans réussis, si chacune suit sa file sans pause.",
        "",
        "| Moment | Situation | Ancienne | Nouvelle | Fin de l'urgent, ancienne"
        " | Fin de l'urgent, nouvelle | Fin de tout, ancienne | Fin de tout, nouvelle"
        " | Plans différents, ancienne | Plans différents, nouvelle |",
        "|" + "---|" * 10,
        *table(
            full,
            ends(OLD, "urgent_done"),
            ends(NEW, "urgent_done"),
            ends(OLD, "all_done"),
            ends(NEW, "all_done"),
            plans(OLD),
            plans(NEW),
        ),
        "",
    ]
    problems = [f"- {t.mode}, {t.case}, essai {t.attempt} : {p}" for t in tries for p in t.problems]
    return "\n".join([*lines, "## Échecs", "", *(problems or ["Aucun."]), ""])


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("au moins 1")
    return value


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[], AgentClient] = default_agent_client,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.comparaison.plans",
        description="Cas de planification : ancienne et nouvelle démarche",
    )
    parser.add_argument("--a-blanc", action="store_true", help="modèle simulé, aucun appel")
    parser.add_argument("--essais", type=_positive, default=3, help="essais par cas et démarche")
    parser.add_argument("--plafond", type=float, default=2.0, help="dépense maximale, en dollars")
    parser.add_argument("--sortie", type=Path, default=ROOT / "docs/eval")
    parser.add_argument("--nom", default=datetime.now().strftime("planification-%Y-%m-%d-%H%M"))
    args = parser.parse_args(argv)
    settings = load_settings()
    model = settings.agent_model
    if model not in PRICES:
        parser.error(f"tarif inconnu pour {model} : l'ajouter dans tools/eval/report.py")
    if agent_hash() != AGENT_UNCHANGED:
        parser.error("la consigne de l'agent a changé : ce n'est plus l'ancienne démarche")
    try:
        client = ScriptedModel() if args.a_blanc else client_factory()
    except RuntimeError as error:  # rien n'a encore été dépensé
        print(f"Clé API introuvable (ANTHROPIC_API_KEY) : {error}", file=sys.stderr)
        return 2

    price_in, price_out, price_read = PRICES[model]
    meter = Meter(
        client,
        lambda: datetime.now(UTC),
        run_id=uuid.uuid4().hex[:6],
        prices=[price_in, price_out, price_read, price_in * CACHE_WRITE],
        budget=args.plafond,
    )
    groups = planning_cases()
    cases = groups[0] + groups[1]
    tries: list[Try] = []
    stopped: str | None = None
    graded = 0  # appels qui appartiennent à un essai noté
    try:
        for attempt in range(1, args.essais + 1):
            for index, case in enumerate(cases, 1):
                for mode in (OLD, NEW):
                    done = try_case(
                        case,
                        mode,
                        attempt,
                        meter=meter,
                        model=model,
                        steps=settings.agent_max_steps,
                    )
                    tries.append(done)
                    graded = len(meter.calls)
                    print(
                        f"[essai {attempt}/{args.essais}, {index}/{len(cases)}] {case.id}, {mode} :"
                        f" {' ; '.join(done.problems) or 'réussi'} · {done.seconds:.1f} s"
                        f" · total {meter.spent:.3f} $",
                        flush=True,
                    )
    except DayStoppedError as error:
        stopped = str(error)
        print(f"Arrêt : {stopped}", file=sys.stderr)
    lost = [sum(c[k] for c in meter.calls[graded:]) for k in TOKENS]
    fresh, read, write, out = lost

    text = render(
        tries,
        groups,
        model=model,
        attempts=args.essais,
        scripted=args.a_blanc,
        error=stopped,
        lost=cost(model, fresh, out, read, write) or 0,
    )
    print("\n" + text)
    if not args.a_blanc and tries:
        output: Path = args.sortie.resolve()
        output.mkdir(parents=True, exist_ok=True)
        (output / f"{args.nom}.md").write_text(text, encoding="utf-8", newline="\n")
        (output / f"{args.nom}.json").write_text(
            json.dumps(
                {"model": model, "error": stopped, "tries": [t.model_dump() for t in tries]},
                ensure_ascii=False,
                indent=1,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"Rapport : {output / args.nom}.md")
    # Un cas raté est un résultat, pas une panne.
    return 1 if stopped else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")  # console Windows
    sys.exit(main())
