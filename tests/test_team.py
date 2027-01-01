"""Corriger, retirer ou reprendre une ouvrière ; renommer un article ou une opération (ADR 0068)."""

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from atelier.day import build_day
from atelier.db import create_all
from atelier.machines import machine_of
from atelier.main import create_app
from atelier.models import (
    Article,
    Card,
    CardStatus,
    Event,
    Operation,
    PunchKind,
    Skill,
    Worker,
)
from atelier.names import codes_named, worker_names
from atelier.planning.service import current_plan, pending_plan, plan_by_code, validate_plan
from atelier.punching import (
    SameNameError,
    UnknownWorkerError,
    create_worker,
    find_worker,
    is_present,
    punch,
)
from atelier.team import rename_worker, restore_worker, retire_effects, retire_worker
from atelier.works import work_choices
from tests.database import database_url
from tests.owner import login_owner
from tests.test_blockages import NOW
from tests.test_machine_workers import LATER, follow, place, text, workshop


@pytest.fixture
def ids(session: Session) -> dict[str, int]:
    return workshop(session)


def worker(session: Session, code: str) -> Worker:
    return session.query(Worker).filter_by(code=code).one()


def retire(session: Session, code: str) -> None:
    retire_worker(session, worker(session, code), at=LATER, min_batches=5, actor="owner")


def planned(session: Session) -> tuple[Worker, list[int]]:
    """Un plan du code, suivi ; rend une ouvrière qui y a du travail, et ses cartes."""
    plan = plan_by_code(session, at=NOW, min_batches=5, actor="owner").plan
    assert plan is not None
    validate_plan(session, plan, at=NOW, min_batches=5, actor="owner")
    her = plan.assignments[0].worker
    return her, [a.card_id for a in plan.assignments if a.worker_id == her.id]


def test_a_first_name_is_corrected_without_leaving_it_in_the_journal(
    session: Session, ids: dict[str, int]
) -> None:
    her = worker(session, "B2")
    rename_worker(session, her, "  Amel   B. ", actor="owner")
    assert her.first_name == "Amel B."
    event = session.query(Event).filter_by(kind="worker.renamed").one()
    assert event.payload == {"code": "B2"}
    with pytest.raises(SameNameError):
        rename_worker(session, her, worker(session, "A1").first_name.upper(), actor="owner")
    for refused in (" ", "x" * 101):
        with pytest.raises(ValueError):
            rename_worker(session, her, refused, actor="owner")


def test_a_double_from_before_the_check_still_saves(session: Session) -> None:
    session.add_all([Worker(code="C1", first_name="Amina"), Worker(code="C2", first_name="Amina")])
    session.flush()
    rename_worker(session, worker(session, "C2"), "Amina", actor="owner")
    assert session.query(Event).filter_by(kind="worker.renamed").count() == 0


def test_retired_her_work_is_to_give_again(session: Session, ids: dict[str, int]) -> None:
    her, cards = planned(session)
    before = current_plan(session)
    assert before is not None and any(u.worker_id == her.id for u in before.machines)
    first = session.get_one(Card, cards[0])
    punch(session, her.code, PunchKind.CARD_START, at=NOW, card_id=first.id)
    effects = retire_effects(session, her, LATER)
    assert effects.present and effects.running and effects.planned == len(cards) - 1

    retire(session, her.code)

    assert not is_present(session, her, LATER) and first.status is CardStatus.TODO
    with pytest.raises(UnknownWorkerError):
        find_worker(session, her.code)
    plan = current_plan(session)
    assert plan is not None
    assert all(a.worker_id != her.id for a in plan.assignments)
    assert all(u.worker_id != her.id for u in plan.machines)
    assert set(cards) <= {u["card_id"] for u in plan.unassigned}
    assert build_day(session, LATER, min_batches=5).plan_outdated  # « Revoir le plan » s'affiche
    again = plan_by_code(session, at=LATER, min_batches=5, actor="owner")
    assert again.plan is not None and not again.violations
    count = session.query(Event).count()
    retire(session, her.code)  # un second clic
    assert session.query(Event).count() == count


def test_a_paused_batch_and_the_usual_machine_are_free(
    session: Session, ids: dict[str, int]
) -> None:
    place(session, ids, "Fin", "B2")
    her, card = worker(session, "B2"), session.get_one(Card, planned(session)[1][0])
    punch(session, "B2", PunchKind.CARD_START, at=NOW, card_id=card.id)
    punch(session, "B2", PunchKind.EXIT, at=NOW + timedelta(minutes=5))
    assert card.status is CardStatus.PAUSED
    retire(session, "B2")
    assert card.status is CardStatus.TODO and machine_of(session, her) is None


def test_a_plan_to_validate_loses_her_too(session: Session, ids: dict[str, int]) -> None:
    plan = plan_by_code(session, at=NOW, min_batches=5, actor="owner").plan
    assert plan is not None
    her = plan.assignments[0].worker
    retire(session, her.code)
    pending = pending_plan(session)
    assert pending is not None and all(a.worker_id != her.id for a in pending.assignments)
    validate_plan(session, pending, at=LATER, min_batches=5, actor="owner")


def test_a_plan_without_her_does_not_change(session: Session, ids: dict[str, int]) -> None:
    cards = [c.id for c in session.query(Card).filter(Card.status == CardStatus.TODO)]
    plan = follow(session, {"A1": cards})
    retire(session, "B2")
    assert current_plan(session) is plan


def test_back_with_her_code_and_skills(session: Session, ids: dict[str, int]) -> None:
    her = worker(session, "B2")
    skills = session.query(Skill).filter_by(worker_id=her.id).count()
    retire(session, "B2")
    create_worker(session, "C3", her.first_name, actor="owner")  # le prénom est libre
    names = worker_names(session)
    assert names["C3"] == her.first_name and names["B2"] == f"{her.first_name} (B2)"
    assert codes_named(names, her.first_name) == ["C3"]
    with pytest.raises(SameNameError):
        restore_worker(session, her, actor="owner")
    rename_worker(session, worker(session, "C3"), "Une autre", actor="owner")
    restore_worker(session, her, actor="owner")
    assert find_worker(session, "B2") is her and skills
    assert session.query(Skill).filter_by(worker_id=her.id).count() == skills


# Écrans ------------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(database_url=database_url(), clock=lambda: LATER)
    create_all(app.state.engine)
    with app.state.session_factory() as session:
        workshop(session)
        planned(session)
        session.commit()
    with TestClient(app, follow_redirects=False) as c:
        c.factory = app.state.session_factory  # type: ignore[attr-defined]
        yield login_owner(c)


def db(client: TestClient) -> Session:
    return client.factory()  # type: ignore[attr-defined,no-any-return]


def pk(client: TestClient, code: str) -> int:
    with db(client) as s:
        return worker(s, code).id


def test_first_name_and_skills_are_saved_together(client: TestClient) -> None:
    url = f"/ouvrieres/{pk(client, 'B2')}"
    with db(client) as s:
        other = worker(s, "A1").first_name
    refused = client.post(url, data={"first_name": other, "can_cut": "on"})
    assert refused.status_code == 422 and text("workers.error.same_name") in refused.text
    with db(client) as s:
        assert not worker(s, "B2").can_cut
    assert client.post(url, data={"first_name": "", "can_cut": "on"}).status_code == 422
    assert client.post(url, data={"first_name": "Nour", "can_cut": "on"}).status_code == 303
    with db(client) as s:
        her = worker(s, "B2")
        assert her.first_name == "Nour" and her.can_cut


def test_retire_asks_first_then_she_can_come_back(client: TestClient) -> None:
    url = f"/ouvrieres/{pk(client, 'A1')}"
    with db(client) as s:
        name = worker(s, "A1").first_name
        worker(s, "A1").can_cut = True
        s.commit()
    page = client.get(f"{url}/retirer").text
    assert text("retire.title", name=name) in page and text("retire.only_she_cuts") in page
    with db(client) as s:
        assert worker(s, "A1").active  # voir ne retire pas
    done = client.post(f"{url}/retirer")
    page = client.get(done.headers["location"]).text
    assert text("workers.retired", name=name) in page and text("day.team.gone") in page
    assert f"{url}/presence" not in page and client.get("/plan").status_code == 200
    assert client.get(f"{url}/pointages").status_code == 404
    assert client.post(url, data={"first_name": "Autre"}).status_code == 404
    assert client.get(f"{url}/retirer").status_code == 303
    back = client.post(f"{url}/reprendre")
    assert f"{url}/presence" in client.get(back.headers["location"]).text


def test_an_operation_is_renamed_everywhere(client: TestClient) -> None:
    with db(client) as s:
        asm, fin = (s.query(Operation).filter_by(code=code).one() for code in ("ASM", "FIN"))
        url, old, other = f"/operations/{asm.id}/nom", asm.name, fin.name
    for name, key, params in (
        (other.upper(), "form.error.operation_known", {"name": other}),
        ("Couture, piqûre", "operations.error.one_name", {}),
        (" ", "form.error.operation", {}),
    ):
        refused = client.post(url, data={"name": name})
        assert refused.status_code == 422 and text(key, **params) in refused.text
    assert client.post(url, data={"name": "Montage"}).status_code == 303
    with db(client) as s:
        assert s.query(Operation).filter_by(code="ASM").one().name == "Montage"
        # Le travail courant renommé n'est pas proposé une seconde fois.
        offered = [work.name for work in work_choices(s, "fr")]
        assert offered.count("Montage") == 1 and old not in offered
        event = s.query(Event).filter_by(kind="operation.renamed").one()
        assert event.payload == {"before": old, "after": "Montage"}


def test_an_article_is_renamed_on_its_sheet(client: TestClient) -> None:
    with db(client) as s:
        article, step = s.query(Article).first(), str(s.query(Operation.id).limit(1).scalar())
        assert article is not None
        pk_ = article.id
        s.add(Article(name="Robe"))
        s.commit()
    url = f"/articles/{pk_}/fiche"
    form = {"instructions": "", "operation_id": step, "minutes": "3"}
    refused = client.post(url, data={**form, "name": "robe"})
    assert refused.status_code == 422 and 'value="robe"' in refused.text
    assert text("form.error.article_known", name="Robe") in refused.text
    assert client.post(url, data={**form, "name": "Veste longue"}).status_code == 303
    assert "Veste longue" in client.get("/articles").text
    assert client.post(url, data=form).status_code == 303  # sans nom : il ne change pas
    with db(client) as s:
        assert s.get_one(Article, pk_).name == "Veste longue"
