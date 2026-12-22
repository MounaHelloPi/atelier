"""Boucle d'apprentissage jouée sur la semaine de démo, sans appel au modèle (ADR 0041).

Réel : la semaine fictive et ses plans, le rapport des écarts, les vérifications, l'effet calculé.
Simulé : les corrections de la propriétaire (un script) et la réponse de l'agent
(`reponse-demo.json`). Rien n'est adopté : la règle attend toujours une eval réelle et une PR.
"""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from atelier.clock import to_local
from atelier.db import create_all, make_engine, make_session_factory
from atelier.demo import MIN_BATCHES, OWNER, PLANNING, _Week, fill
from atelier.models import Event, Plan, Worker
from atelier.planning.learning import WeekReport, weekly_report
from atelier.planning.planner import build_plan, card_minutes
from atelier.planning.rules import Rules, parse_rules
from atelier.planning.schemas import CardView, PlanProposal, Snapshot
from atelier.planning.service import (
    DEFAULT_RULES,
    PlanRefusedError,
    build_snapshot,
    change_assignment,
    plan_as_proposal,
    plan_by_code,
    validate_plan,
)
from tools.apprentissage import proposal
from tools.apprentissage.report import render

NOW = datetime(2027, 1, 15, 8, 0)  # UTC : le matin de la démo
ANSWER = Path(__file__).with_name("reponse-demo.json")
REASONS = ("garder le lot chez la même ouvrière", "elle connaît déjà ce lot", None)


def _splits(snapshot: Snapshot, plan: PlanProposal) -> tuple[list[tuple[CardView, str]], int]:
    """Étapes qui changent de mains alors que celle qui a fait la précédente, présente, sait les
    faire (carte et code de celle-ci) ; et nombre d'étapes où ce choix se posait."""
    given = {a.card_id: a.worker_code for a in plan.assignments}
    able = {w.code: set(w.operations) for w in snapshot.workers if w.present}
    split, possible = [], 0
    for card in snapshot.cards:
        last = proposal.previous_code(snapshot, plan, card)
        if card.id not in given or card.status != "todo" or last is None:
            continue
        if card.operation not in able.get(last, set()):
            continue
        possible += 1
        if given[card.id] != last:
            split.append((card, last))
    return split, possible


class _LearningWeek(_Week):
    """La semaine de démo, avec des plans proposés par le code et corrigés chaque matin par une
    propriétaire simulée : au plus une étape par jour rendue à l'ouvrière du lot."""

    changes = 0

    def plan(self) -> None:
        plan = plan_by_code(self.session, at=self.at, min_batches=MIN_BATCHES, actor=OWNER).plan
        assert plan is not None
        if to_local(self.at).time() == PLANNING:
            self._correct(plan)
        validate_plan(self.session, plan, at=self.at, min_batches=MIN_BATCHES, actor=OWNER)
        self.replan = False

    def _correct(self, plan: Plan) -> None:
        snapshot = build_snapshot(self.session, self.at, min_batches=MIN_BATCHES)
        current = plan_as_proposal(plan)
        for card, worker in _splits(snapshot, current)[0]:
            queue = sum(a.worker_code == worker for a in current.assignments)
            try:
                change_assignment(
                    self.session,
                    plan,
                    card.id,
                    worker,
                    queue,
                    at=self.at,
                    min_batches=MIN_BATCHES,
                    actor=OWNER,
                    reason=REASONS[self.changes % len(REASONS)],
                )
            except PlanRefusedError:
                continue
            self.changes += 1
            return


@dataclass(frozen=True)
class Effect:
    """Tous les plans de la semaine, recalculés avec des règles données."""

    split: int
    possible: int
    alerts: int
    longest: int  # file la plus longue, en minutes, moyenne des plans


def measure(snapshots: list[Snapshot], rules: Rules) -> Effect:
    split = possible = alerts = longest = 0
    for snapshot in snapshots:
        plan = build_plan(snapshot, rules)
        moved, choices = _splits(snapshot, plan)
        split, possible, alerts = split + len(moved), possible + choices, alerts + len(plan.alerts)
        minutes = {c.id: card_minutes(c) for c in snapshot.cards}
        queues: Counter[str] = Counter()
        for a in plan.assignments:
            queues[a.worker_code] += minutes[a.card_id]
        longest += max(queues.values(), default=0)
    return Effect(split, possible, alerts, round(longest / max(len(snapshots), 1)))


@dataclass
class Demonstration:
    outcome: proposal.Outcome
    report: WeekReport
    paths: list[Path]
    before: Effect
    after: Effect | None


def _decisions(session: Session) -> list[Snapshot]:
    events = session.query(Event).filter_by(kind="plan.decision").order_by(Event.id)
    return [Snapshot.model_validate(e.payload["snapshot"]) for e in events]


def run(output: Path, *, answer: Path = ANSWER) -> Demonstration:
    engine = make_engine("sqlite://")
    create_all(engine)
    try:
        with make_session_factory(engine)() as session:
            fill(session, NOW, week_type=_LearningWeek)
            session.commit()
            monday = NOW.date() - timedelta(days=NOW.weekday())
            report = weekly_report(session, monday)
            workers = session.query(Worker.code, Worker.first_name).all()
            snapshots = _decisions(session)
    finally:
        engine.dispose()
    outcome = proposal.replay(
        proposal.RuleProposal.model_validate(json.loads(answer.read_text(encoding="utf-8"))),
        rules=DEFAULT_RULES,
        report=report,
        worker_codes={code for code, _ in workers},
        first_names={name for _, name in workers},
    )
    year, week, _ = monday.isocalendar()
    paths = proposal.write(
        output / f"{year}-W{week:02d}",
        outcome=outcome,
        model=f"SIMULÉ ({answer.name})",
        rules_before=DEFAULT_RULES,
        report_text=render(report),
    )
    after = measure(snapshots, parse_rules(outcome.rules)) if outcome.accepted else None
    return Demonstration(
        outcome, report, paths, measure(snapshots, parse_rules(DEFAULT_RULES)), after
    )


def summary(demo: Demonstration) -> str:
    out = [
        "Démonstration sur la semaine de démo. Corrections de la propriétaire et réponse de "
        "l'agent SIMULÉES ; aucun appel au modèle.",
        f"1. Écarts : {len(demo.report.changes)} corrections sur "
        f"{demo.report.outcomes.total()} plans de la semaine.",
    ]
    if demo.after is None:
        return "\n".join([*out, f"2. Règle refusée : {', '.join(demo.outcome.refusals)}."])
    current, proposed = demo.outcome.followed
    return "\n".join(
        [
            *out,
            "2. Règle proposée, lue par le planificateur et acceptée par les vérifications.",
            f"3. Corrections retrouvées sans la propriétaire : {current} avec les règles "
            f"actuelles, {proposed} avec la règle proposée, sur {demo.outcome.total}.",
            f"4. Tous les plans de la semaine recalculés : {demo.before.split} étapes changent de "
            f"mains alors que la même ouvrière pouvait continuer (sur {demo.before.possible}), "
            f"puis {demo.after.split} (sur "
            f"{demo.after.possible}) ; alertes de délai : {demo.before.alerts}, puis "
            f"{demo.after.alerts} ; file la plus longue, en moyenne : {demo.before.longest} min, "
            f"puis {demo.after.longest} min.",
            "5. Rien n'est en service : il reste l'eval réelle, `adopter`, puis la fusion.",
            *(f"- {path.as_posix()}" for path in demo.paths),
        ]
    )
