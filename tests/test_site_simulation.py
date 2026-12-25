"""Simulation en ligne (`site/`) : son planificateur JavaScript donne le même plan que le code."""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from atelier.clock import to_local
from atelier.planning.planner import build_plan
from atelier.planning.rules import parse_rules
from atelier.planning.schemas import Snapshot
from atelier.planning.service import DEFAULT_RULES
from tests.test_planner import AT, card, cutting, random_workshop, worker

SITE = Path(__file__).resolve().parent.parent / "site"
RULES = parse_rules(DEFAULT_RULES)
RANKING = [c.value for c in RULES.ranking]
NODE = shutil.which("node")

_RUN = """
const { buildPlan } = require(process.argv[1]);
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const plans = cases.map((c) => buildPlan(c.snapshot, c.ranking, c.at));
process.stdout.write(JSON.stringify(plans));
"""


def browser_plans(snapshots: list[Snapshot]) -> list[dict[str, Any]]:
    assert NODE is not None
    cases = [
        {
            "snapshot": s.model_dump(mode="json"),
            "ranking": RANKING,
            "at": to_local(s.at).isoformat(timespec="minutes"),
        }
        for s in snapshots
    ]
    done = subprocess.run(
        [NODE, "-e", _RUN, str(SITE / "planificateur.js")],
        input=json.dumps(cases),
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(done.stdout)


def site_data() -> dict[str, Any]:
    text = (SITE / "donnees.js").read_text(encoding="utf-8")
    return json.loads(text.split("const DONNEES = ", 1)[1].rstrip().removesuffix(";"))


def late_workshops() -> list[Snapshot]:
    """Délais impossibles : lots longs et coupes suivies de travail, échéances proches."""
    rng = random.Random(7)
    found = []
    for _ in range(200):
        cards = []
        for i in range(1, rng.randint(2, 8)):
            due = AT.date().replace(day=11 + rng.randint(0, 3))
            coming = [{"operation": "ASM", "minutes": rng.randint(1, 5000)}]
            if rng.random() < 0.5:
                cards.append(cutting(i, due_date=due, next=coming, quantity=rng.randint(1, 900)))
            else:
                cards.append(card(i, due_date=due, estimated_minutes=rng.randint(1, 5000)))
        workers = [worker(f"C{i:02}") for i in range(1, rng.randint(2, 4))]
        found.append(Snapshot(at=AT, workers=workers, cards=cards))
    return found


# Le site ne connaît pas le travail choisi pour la journée (ADR 0042) : aucune carte mise de côté.
ONLY_IN_THE_TOOL = {"summary": True, "unassigned": {"__all__": {"held"}}}


@pytest.mark.skipif(NODE is None, reason="Node.js absent : comparaison faite en CI")
def test_browser_and_code_build_the_same_plans() -> None:
    rng = random.Random(20270115)
    snapshots = [random_workshop(rng) for _ in range(500)] + late_workshops()
    snapshots += [random_workshop(rng, machines=0.3) for _ in range(500)]
    snapshots.append(Snapshot.model_validate(site_data()["snapshot"]))
    expected = [build_plan(s, RULES) for s in snapshots]
    assert sum(bool(p.alerts) for p in expected) > 50
    assert sum(bool(p.unassigned) for p in expected) > 50
    for snapshot, plan, got in zip(snapshots, expected, browser_plans(snapshots), strict=True):
        assert got == plan.model_dump(mode="json", exclude=ONLY_IN_THE_TOOL), snapshot


def test_online_data_follow_the_rules_file_and_hold_only_codes() -> None:
    data = site_data()
    assert data["ranking"] == RANKING
    assert all(re.fullmatch(r"C\d\d", w["code"]) for w in data["snapshot"]["workers"])


def test_site_is_one_page_without_outside_resource() -> None:
    assert [p.name for p in SITE.glob("*.html")] == ["index.html"]
    page = (SITE / "index.html").read_text(encoding="utf-8")
    assert not re.findall(r'(?:src|action)="(?:https?:)?//', page)
    assert not re.findall(r'<link[^>]+href="(?:https?:)?//', page)
    for script in SITE.glob("*.js"):
        assert not re.search(r"fetch\(|XMLHttpRequest|https?://", script.read_text("utf-8"))
