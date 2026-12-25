"""Machines, habitudes et panne (tâches 8.19 et 8.24, ADR 0056 et 0060) : habitude, machine du
jour, panne, « Sans tâche »."""

from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy.orm import Session

from atelier.board import without_task
from atelier.breakdowns import break_down, stranded
from atelier.corrections import cancel_punch
from atelier.day import build_day
from atelier.db import create_all
from atelier.i18n import translate
from atelier.machines import MachineError, add_machine, place_worker, remove_machine, set_down
from atelier.main import create_app
from atelier.models import Card, CardStatus, Event, Machine, Plan, PlanStatus, PunchKind, Worker
from atelier.planning.schemas import PlannedCard, PlanProposal, UnassignedCard
from atelier.planning.service import (
    change_machine,
    current_plan,
    manual_plan,
    pending_plan,
    plan_by_code,
    replay_decision,
    set_skills,
    validate_plan,
)
from atelier.punching import card_duration_seconds, create_worker, current_card, find_worker, punch
from tests.database import database_url
from tests.owner import login_owner
from tests.test_blockages import NOW, T0, _workshop

FORM = {"content-type": "application/x-www-form-urlencoded"}
LATER = NOW + timedelta(minutes=30)


def text(key: str, **params: object) -> str:
    return str(escape(translate("fr", key, **params)))


@pytest.fixture
def ids(session: Session) -> dict[str, int]:
    return workshop(session)


def workshop(session: Session) -> dict[str, int]:
    """A1 et B2, présentes, savent tout faire ; deux assembleuses et deux machines de finition."""
    ids = _workshop(session)
    other = create_worker(session, "B2", "Autresecret", actor="owner")
    set_skills(session, other, {ids["ASM"], ids["FIN"]}, can_cut=False, actor="owner")
    punch(session, "B2", PunchKind.ARRIVAL, at=T0)
    for name, operation in (
        ("Assembleuse 1", "ASM"),
        ("Assembleuse 2", "ASM"),
        ("Fin", "FIN"),
        ("Fin 2", "FIN"),
    ):
        ids[name] = add_machine(session, name, ids[operation], actor="owner").id
    return ids


def machine(session: Session, ids: dict[str, int], name: str) -> Machine:
    return session.get_one(Machine, ids[name])


def place(session: Session, ids: dict[str, int], name: str, code: str | None) -> None:
    worker = find_worker(session, code) if code else None
    place_worker(session, machine(session, ids, name), worker, actor="owner")


def proposed(queues: dict[str, list[int]]) -> PlanProposal:
    return PlanProposal(
        assignments=[
            PlannedCard(card_id=card, worker_code=code, position=i)
            for code, cards in queues.items()
            for i, card in enumerate(cards)
        ]
    )


def switch(session: Session, plan: Plan, machine_id: int, code: str) -> None:
    change_machine(session, plan, machine_id, code, at=NOW, min_batches=5, actor="owner")


def used(plan: Plan) -> dict[str, str]:
    return {u.machine.name: u.worker.code for u in plan.machines}


def follow(session: Session, queues: dict[str, list[int]], aside: Sequence[int] = ()) -> Plan:
    proposal = PlanProposal(
        assignments=[
            PlannedCard(card_id=card, worker_code=code, position=i)
            for code, cards in queues.items()
            for i, card in enumerate(cards)
        ],
        unassigned=[UnassignedCard(card_id=c, reason="", held=True) for c in aside],
    )
    plan = manual_plan(session, proposal, at=NOW, actor="owner", min_batches=5)
    validate_plan(session, plan, at=NOW, actor="owner", min_batches=5)
    return plan


def breakdown(session: Session, ids: dict[str, int], name: str, at: datetime = LATER) -> None:
    break_down(session, machine(session, ids, name), at=at, actor="owner", min_batches=5)


def given(session: Session) -> dict[int, str]:
    plan = current_plan(session)
    assert plan is not None
    session.refresh(plan)
    return {a.card_id: a.worker.code for a in plan.assignments}


def idle(session: Session, at: datetime = LATER) -> set[str]:
    return {w.code for w in without_task(session, at)}


# Placement -------------------------------------------------------------------------------
def test_one_machine_per_worker_and_one_worker_per_machine(
    session: Session, ids: dict[str, int]
) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    place(session, ids, "Assembleuse 2", "A1")
    assert machine(session, ids, "Assembleuse 1").worker is None
    place(session, ids, "Assembleuse 2", "B2")
    first, second = machine(session, ids, "Assembleuse 1"), machine(session, ids, "Assembleuse 2")
    assert (first.worker, second.worker and second.worker.code) == (None, "B2")
    place(session, ids, "Assembleuse 2", None)
    assert session.query(Machine).filter(Machine.worker_id.is_not(None)).count() == 0


def test_placement_is_refused_without_the_skill_or_on_a_broken_machine(
    session: Session, ids: dict[str, int]
) -> None:
    set_skills(session, find_worker(session, "A1"), {ids["FIN"]}, can_cut=False, actor="owner")
    with pytest.raises(MachineError) as err:
        place(session, ids, "Assembleuse 1", "A1")
    assert err.value.key == "machine.error.skill"
    breakdown(session, ids, "Fin")
    with pytest.raises(MachineError) as err:
        place(session, ids, "Fin", "A1")
    assert err.value.key == "machine.error.down"


def test_cutting_table_needs_someone_who_cuts(session: Session, ids: dict[str, int]) -> None:
    table = add_machine(session, "Table", None, actor="owner")
    worker = find_worker(session, "A1")
    with pytest.raises(MachineError):
        place_worker(session, table, worker, actor="owner")
    worker.can_cut = True
    place_worker(session, table, worker, actor="owner")
    assert table.worker is worker


def test_lost_skill_or_removed_machine_frees_the_worker(
    session: Session, ids: dict[str, int]
) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    set_skills(session, find_worker(session, "A1"), {ids["FIN"]}, can_cut=False, actor="owner")
    assert machine(session, ids, "Assembleuse 1").worker is None
    place(session, ids, "Fin", "A1")
    remove_machine(session, machine(session, ids, "Fin"), actor="owner")
    assert machine(session, ids, "Fin").worker is None


def test_journal_keeps_the_code_only(session: Session, ids: dict[str, int]) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    place(session, ids, "Assembleuse 1", "A1")  # rien ne change, rien n'est noté
    place(session, ids, "Assembleuse 1", None)
    events = session.query(Event).filter(Event.kind.in_(["machine.placed", "machine.freed"]))
    assert [(e.kind, e.payload) for e in events.order_by(Event.id)] == [
        ("machine.placed", {"worker": "A1"}),
        ("machine.freed", {"worker": "A1"}),
    ]


# Panne -------------------------------------------------------------------------------------
def test_breakdown_leaves_the_worker_without_task_and_her_lots_to_do(
    session: Session, ids: dict[str, int]
) -> None:
    old = follow(session, {"A1": [ids["ASM1"], ids["ASM2"]], "B2": [ids["FIN1"], ids["FIN2"]]})
    place(session, ids, "Assembleuse 1", "A1")
    punch(session, "A1", PunchKind.CARD_START, at=NOW, card_id=ids["ASM1"])
    assert "A1" not in idle(session, NOW)

    breakdown(session, ids, "Assembleuse 1")

    broken = machine(session, ids, "Assembleuse 1")
    assert broken.worker is not None and broken.down_since == LATER  # l'habitude reste
    card = session.get_one(Card, ids["ASM1"])
    assert card.status is CardStatus.TODO
    assert current_card(session, find_worker(session, "A1")) is None
    assert card_duration_seconds(session, card) == 30 * 60  # le temps déjà travaillé reste
    # Les finitions attendent l'étape d'avant : elles sortent du plan avec elle.
    assert given(session) == {}
    assert idle(session) == {"A1", "B2"}
    assert old.status is PlanStatus.SUPERSEDED  # l'ancien plan garde son histoire
    assert len(old.assignments) == 4


def test_the_other_worker_keeps_her_own_work(session: Session, ids: dict[str, int]) -> None:
    follow(session, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
    place(session, ids, "Assembleuse 1", "A1")
    breakdown(session, ids, "Assembleuse 1")
    assert given(session) == {ids["ASM2"]: "B2", ids["FIN2"]: "B2"}
    assert idle(session) == {"A1"}


def test_another_worker_can_take_the_stopped_lot(session: Session, ids: dict[str, int]) -> None:
    follow(session, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
    place(session, ids, "Assembleuse 1", "A1")
    punch(session, "A1", PunchKind.CARD_START, at=NOW, card_id=ids["ASM1"])
    breakdown(session, ids, "Assembleuse 1")
    punch(session, "B2", PunchKind.CARD_START, at=LATER, card_id=ids["ASM1"])
    assert current_card(session, find_worker(session, "A1")) is None
    punch(session, "B2", PunchKind.CARD_END, at=LATER + timedelta(minutes=10), card_id=ids["ASM1"])
    assert card_duration_seconds(session, session.get_one(Card, ids["ASM1"])) == 40 * 60


def test_a_paused_lot_of_that_machine_is_freed_too(session: Session, ids: dict[str, int]) -> None:
    follow(session, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
    place(session, ids, "Assembleuse 1", "A1")
    punch(session, "A1", PunchKind.CARD_START, at=T0, card_id=ids["ASM1"])
    punch(session, "A1", PunchKind.EXIT, at=NOW)
    breakdown(session, ids, "Assembleuse 1")
    assert session.get_one(Card, ids["ASM1"]).status is CardStatus.TODO
    punch(session, "A1", PunchKind.RETURN, at=LATER)
    assert current_card(session, find_worker(session, "A1")) is None


def test_work_started_elsewhere_is_not_interrupted(session: Session, ids: dict[str, int]) -> None:
    session.get_one(Card, ids["ASM1"]).status = CardStatus.DONE
    punch(session, "A1", PunchKind.CARD_START, at=NOW, card_id=ids["FIN1"])
    place(session, ids, "Assembleuse 1", "A1")
    breakdown(session, ids, "Assembleuse 1")
    assert session.get_one(Card, ids["FIN1"]).status is CardStatus.IN_PROGRESS


def test_waiting_plan_gives_her_lots_back_too(session: Session, ids: dict[str, int]) -> None:
    proposal = PlanProposal(
        assignments=[
            PlannedCard(card_id=ids[name], worker_code=code, position=i)
            for code, names in (("A1", ("ASM1", "FIN1")), ("B2", ("ASM2", "FIN2")))
            for i, name in enumerate(names)
        ]
    )
    plan = manual_plan(session, proposal, at=NOW, actor="owner", min_batches=5)
    place(session, ids, "Assembleuse 1", "A1")
    breakdown(session, ids, "Assembleuse 1")
    assert pending_plan(session) is plan
    assert {a.worker.code for a in plan.assignments} == {"B2"}
    validate_plan(session, plan, at=LATER, actor="owner", min_batches=5)


def test_breakdown_of_a_machine_the_plan_does_not_use_changes_nothing(
    session: Session, ids: dict[str, int]
) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    plan = follow(session, {"A1": [ids["ASM1"], ids["ASM2"], ids["FIN1"], ids["FIN2"]]})
    breakdown(session, ids, "Assembleuse 2")
    assert current_plan(session) is plan and len(given(session)) == 4


def test_breakdown_frees_the_one_of_the_day_not_the_usual_one(
    session: Session, ids: dict[str, int]
) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    place(session, ids, "Assembleuse 2", "B2")
    rows = {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]}
    waiting = manual_plan(session, proposed(rows), at=NOW, actor="owner", min_batches=5)
    switch(session, waiting, ids["Assembleuse 1"], "B2")
    validate_plan(session, waiting, at=NOW, actor="owner", min_batches=5)
    breakdown(session, ids, "Assembleuse 1")
    assert given(session) == {ids["ASM1"]: "A1", ids["FIN1"]: "A1"}
    assert [w.code for w in stranded(session, LATER)] == ["B2"]


def test_her_other_work_stays_when_one_machine_stops(session: Session, ids: dict[str, int]) -> None:
    session.get_one(Card, ids["ASM1"]).status = CardStatus.DONE
    follow(session, {"A1": [ids["FIN1"], ids["ASM2"]]}, aside=[ids["FIN2"]])
    breakdown(session, ids, "Assembleuse 1")
    assert given(session) == {ids["FIN1"]: "A1"} and "A1" not in idle(session)


def test_second_click_does_nothing(session: Session, ids: dict[str, int]) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    breakdown(session, ids, "Assembleuse 1", NOW)
    before = session.query(Event).count()
    breakdown(session, ids, "Assembleuse 1")
    assert session.query(Event).count() == before
    assert machine(session, ids, "Assembleuse 1").down_since == NOW


def test_stop_by_mistake_can_be_cancelled(session: Session, ids: dict[str, int]) -> None:
    """La correction de pointage remet le lot en cours, comme pour un départ."""
    place(session, ids, "Assembleuse 1", "A1")
    punch(session, "A1", PunchKind.CARD_START, at=NOW, card_id=ids["ASM1"])
    freed = break_down(
        session, machine(session, ids, "Assembleuse 1"), at=LATER, actor="owner", min_batches=5
    )
    assert freed is not None and freed.punch_id is not None
    cancel_punch(session, freed.punch_id, reason="fausse panne", actor="owner")
    running = current_card(session, find_worker(session, "A1"))
    assert running is not None and running.id == ids["ASM1"]


def test_nobody_is_without_task_before_a_plan(session: Session, ids: dict[str, int]) -> None:
    assert idle(session) == set()


def test_set_down_alone_keeps_the_worker(session: Session, ids: dict[str, int]) -> None:
    """`set_down` ne touche qu'à la machine : la panne complète passe par `break_down`."""
    place(session, ids, "Assembleuse 1", "A1")
    set_down(session, machine(session, ids, "Assembleuse 1"), at=NOW, actor="owner")
    assert machine(session, ids, "Assembleuse 1").worker is not None


# Écrans --------------------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), clock=lambda: LATER, replan_check_seconds=None)
    create_all(app.state.engine)
    with TestClient(app) as c:
        login_owner(c)
        yield c


def test_owner_places_a_worker_then_notes_the_breakdown(client: TestClient) -> None:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        ids = workshop(s)
        follow(s, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
        worker_id = find_worker(s, "A1").id
        s.commit()
    url = f"/machines/{ids['Assembleuse 1']}"
    page = client.post(f"{url}/ouvriere", content=f"worker={worker_id}", headers=FORM)
    assert page.status_code == 200
    assert text("machine.worker", worker="Prénomsecret (A1)") in page.text
    assert text("worker.no_task") not in page.text

    page = client.post(f"{url}/panne")
    assert text("machine.no_task_title") in page.text and "Prénomsecret (A1)" in page.text
    assert text("plan.review") in page.text
    for path in ("/plan", "/ouvrieres"):
        assert client.get(path).text.count(text("worker.no_task")) == 1
    assert text("plan.reason.machine") in client.get("/plan").text
    # Au mur, aucune cause ni mention : seulement « rien de prévu ».
    assert text("worker.no_task") not in client.get("/grand-ecran").text
    history = client.get(f"/ouvrieres/{worker_id}/pointages")
    assert history.status_code == 200


def test_only_the_breakdown_puts_her_name_on_the_machines_screen(
    session: Session, ids: dict[str, int]
) -> None:
    """B2 n'a rien à faire, mais sa machine marche : elle n'est pas dans l'alerte."""
    follow(
        session,
        {"A1": [ids["ASM1"], ids["ASM2"], ids["FIN1"], ids["FIN2"]]},
    )
    place(session, ids, "Assembleuse 1", "A1")
    assert stranded(session, NOW) == []
    breakdown(session, ids, "Assembleuse 1")
    assert idle(session) == {"A1", "B2"}
    assert [w.code for w in stranded(session, LATER)] == ["A1"]
    plan = plan_by_code(session, at=LATER, min_batches=5, actor="owner").plan
    assert plan is not None
    validate_plan(session, plan, at=LATER, min_batches=5, actor="owner")
    assert stranded(session, LATER) == []


@pytest.mark.parametrize("worker", ["999", "abc", "-1"])
def test_unknown_worker_is_refused(client: TestClient, worker: str) -> None:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        ids = workshop(s)
        s.commit()
    page = client.post(f"/machines/{ids['Fin']}/ouvriere", content=f"worker={worker}", headers=FORM)
    assert page.status_code == 422 and text("machine.error.worker") in page.text


def test_the_punching_post_cannot_stop_a_lot(client: TestClient) -> None:
    """`card_stop` vient d'une panne notée par la propriétaire, jamais du poste."""
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        workshop(s)
        s.commit()
    page = client.post("/pointage", content="code=A1&action=card_stop", headers=FORM)
    assert page.status_code == 422
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        assert s.query(Worker).count() == 2


# Le plan proposé après la panne reste celui du code -------------------------------------------
def test_reviewing_the_plan_gives_work_again(client: TestClient) -> None:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        ids = workshop(s)
        follow(s, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
        place(s, ids, "Assembleuse 1", "A1")
        s.commit()
    client.post(f"/machines/{ids['Assembleuse 1']}/panne")
    assert client.post("/plan/changer").status_code == 200
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        waiting = pending_plan(s)
        assert waiting is not None
        assert {u["card_id"] for u in waiting.unassigned} == {ids["ASM1"], ids["FIN1"]}


# Le plan partage les machines (tâche 8.24, ADR 0060) ---------------------------------------------
def by_code(session: Session, at: datetime = NOW) -> Plan:
    plan = plan_by_code(session, at=at, min_batches=5, actor="owner").plan
    assert plan is not None
    session.refresh(plan)
    return plan


def test_the_code_starts_from_the_habits(session: Session, ids: dict[str, int]) -> None:
    place(session, ids, "Assembleuse 1", "B2")
    assert used(by_code(session))["Assembleuse 1"] == "B2"


def test_the_usual_machine_goes_to_the_one_without_any(
    session: Session, ids: dict[str, int]
) -> None:
    """L'exemple de la porteuse du projet, avec une seule machine d'assemblage."""
    set_skills(session, find_worker(session, "B2"), {ids["ASM"]}, can_cut=False, actor="owner")
    remove_machine(session, machine(session, ids, "Assembleuse 2"), actor="owner")
    place(session, ids, "Assembleuse 1", "A1")
    session.get_one(Card, ids["ASM1"]).status = CardStatus.DONE  # une finition est prête
    plan = by_code(session)
    assert used(plan)["Assembleuse 1"] == "B2" and used(plan)["Fin"] == "A1"
    usual = machine(session, ids, "Assembleuse 1").worker
    assert usual is not None and usual.code == "A1"  # l'habitude ne change pas


def test_changing_a_habit_leaves_the_followed_plan_alone(
    session: Session, ids: dict[str, int]
) -> None:
    follow(session, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
    place(session, ids, "Fin", "B2")
    assert not build_day(session, NOW, min_batches=5).plan_outdated


def test_after_a_breakdown_a_new_plan_uses_the_other_machine(
    session: Session, ids: dict[str, int]
) -> None:
    follow(session, {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]})
    breakdown(session, ids, "Assembleuse 1")
    assert build_day(session, LATER, min_batches=5).plan_outdated
    plan = by_code(session, LATER)
    assert len(plan.assignments) == 4 and "Assembleuse 1" not in used(plan)


# Changer la machine du jour ---------------------------------------------------------------------
def test_two_workers_swap_their_machines_for_the_day(session: Session, ids: dict[str, int]) -> None:
    place(session, ids, "Assembleuse 1", "A1")
    rows = {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]}
    plan = manual_plan(session, proposed(rows), at=NOW, actor="owner", min_batches=5)
    assert used(plan) == {
        "Assembleuse 1": "A1",
        "Assembleuse 2": "B2",
        "Fin": "A1",
        "Fin 2": "B2",
    }
    switch(session, plan, ids["Assembleuse 1"], "B2")
    session.refresh(plan)
    assert (used(plan)["Assembleuse 1"], used(plan)["Assembleuse 2"]) == ("B2", "A1")
    assert {a.card_id: a.worker.code for a in plan.assignments}[ids["ASM1"]] == "A1"
    usual = machine(session, ids, "Assembleuse 1").worker
    assert usual is not None and usual.code == "A1"
    validate_plan(session, plan, at=NOW, actor="owner", min_batches=5)
    last = session.query(Event).filter_by(kind="plan.machine_changed").one()
    assert replay_decision(session, last.id) == []


def test_taking_a_machine_takes_the_work_planned_on_it(
    session: Session, ids: dict[str, int]
) -> None:
    rows = {"A1": [ids["ASM1"], ids["ASM2"]], "B2": [ids["FIN1"], ids["FIN2"]]}
    plan = manual_plan(session, proposed(rows), at=NOW, actor="owner", min_batches=5)
    switch(session, plan, ids["Assembleuse 1"], "B2")
    session.refresh(plan)
    assert used(plan) == {"Assembleuse 1": "B2", "Fin": "B2"}
    assert {a.worker.code for a in plan.assignments} == {"B2"}


def test_a_machine_in_use_does_not_change_hands(session: Session, ids: dict[str, int]) -> None:
    rows = {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]}
    follow(session, rows)
    punch(session, "A1", PunchKind.CARD_START, at=NOW, card_id=ids["ASM1"])
    plan = manual_plan(session, proposed(rows), at=NOW, actor="owner", min_batches=5)
    with pytest.raises(ValueError):
        switch(session, plan, ids["Assembleuse 1"], "B2")


def test_owner_changes_the_machine_of_the_day_on_the_plan(client: TestClient) -> None:
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        ids = workshop(s)
        place(s, ids, "Assembleuse 1", "A1")
        rows = {"A1": [ids["ASM1"], ids["FIN1"]], "B2": [ids["ASM2"], ids["FIN2"]]}
        plan = manual_plan(s, proposed(rows), at=LATER, actor="owner", min_batches=5)
        plan_id = plan.id
        s.commit()
    page = client.get("/plan").text
    assert text("plan.machines") in page and "Assembleuse 1, Fin<" in page
    url = f"/plan/{plan_id}/machine"
    page = client.post(url, content=f"machine={ids['Assembleuse 1']}&vers=B2", headers=FORM).text
    assert "Assembleuse 2, Fin<" in page  # la colonne de A1
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        assert machine(s, ids, "Assembleuse 1").worker.code == "A1"
    for wrong in ("machine=abc&vers=B2", "machine=999&vers=B2", f"machine={ids['Fin']}&vers=ZZ"):
        refused = client.post(url, content=wrong, headers=FORM)
        assert refused.status_code == 422 and text("plan.error.machine") in refused.text
