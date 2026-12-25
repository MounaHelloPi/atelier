"""Atelier fictif des cas de chat : base jetable, vrais outils, faux catalogue de boutique.

- Article 1, Hoodie : fiche faite, références HOOD-S et HOOD-M ; ordre n° 1 en brouillon.
- Article 2, Pantalon : sans fiche, référence PANT-M connue de la boutique seulement.
- Ordre n° 2 (Hoodie) lancé : une coupe à faire.
- Ordre n° 3 (Hoodie, 12 HOOD-S) lancé : sa coupe (carte 2) est finie, quantité coupée à saisir.
- Ouvrières Amina (C01) et Samira (C02) présentes, toutes deux formées à l'assemblage et à la coupe.
- Opération FINIT « Finition » : hors fiche, personne ne la sait encore (tâche 3.6).

Cas avec `waiting_plan` : un ordre n° 4 (Hoodie, 8 HOOD-S) est lancé en plus, et la conversation
montre déjà un plan à valider, construit par le code.
Cas avec `machines` : deux machines d'assemblage, Amina placée sur la première (ADR 0056).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime

from pydantic import BaseModel
from sqlalchemy import Engine

from atelier.chat.agent import ChatTurn, run_chat
from atelier.chat.plans import plan_without_agent
from atelier.chat.service import conversation
from atelier.chat.tools import ChatToolbox, PlanRefusal, kind_of
from atelier.cutting import cutting_cards
from atelier.db import make_session_factory
from atelier.machines import add_machine, place_worker
from atelier.models import Article, CardStatus, ChatAuthor, ChatMessage, Operation, PunchKind
from atelier.orders import StepInput, create_order, launch_order, save_tech_sheet
from atelier.planning.agent import AgentClient
from atelier.planning.schemas import Wishes
from atelier.planning.service import set_skills
from atelier.punching import create_worker, find_worker, punch
from atelier.shop import FakeShop
from tools.scratch_database import scratch_database

NOW = datetime(2027, 1, 11, 8, 0)  # lundi
ASKED = "Fais-moi un nouveau plan."  # message d'avant, quand un plan attend
SKUS = ("HOOD-S", "HOOD-M", "PANT-M")


class ChatCardOutput(BaseModel):
    kind: str
    payload: dict[str, object]


class ChatOutput(BaseModel):
    """Ce que la propriétaire verrait : une réponse et, peut-être, une carte ou un plan
    demandé (le plan lui-même a ses propres cas)."""

    answer: str
    card: ChatCardOutput | None = None
    plan_requested: bool = False
    wish: Wishes | None = None  # plan refusé : ce que le suivant doit respecter


@contextmanager
def toolbox(
    text: str, screen: str, *, waiting_plan: bool = False, machines: bool = False
) -> Iterator[tuple[ChatToolbox, list[dict[str, object]]]]:
    with scratch_database() as engine:
        yield from _toolbox(engine, text, screen, waiting_plan, machines)


def _toolbox(
    engine: Engine, text: str, screen: str, waiting_plan: bool, machines: bool
) -> Iterator[tuple[ChatToolbox, list[dict[str, object]]]]:
    factory = make_session_factory(engine)
    shop = FakeShop(dict.fromkeys(SKUS, "active"))
    with factory() as s:
        sewing = Operation(code="ASSEMB", name="Assemblage")
        hoodie = Article(name="Hoodie")
        s.add_all([sewing, hoodie, Operation(code="FINIT", name="Finition")])
        s.flush()
        s.add(Article(name="Pantalon"))
        step = StepInput(operation_id=sewing.id, estimated_seconds_per_piece=300)
        save_tech_sheet(s, hoodie, instructions="", steps=[step], actor="owner")
        for code, name in (("C01", "Amina"), ("C02", "Samira")):
            worker = create_worker(s, code, name, actor="owner")
            set_skills(s, worker, {sewing.id}, can_cut=True, actor="owner")
            punch(s, code, PunchKind.ARRIVAL, at=NOW)
        lines = {"HOOD-S": 10, "HOOD-M": 10}
        create_order(s, shop, hoodie, lines, date(2027, 1, 22), actor="owner")
        running = create_order(s, shop, hoodie, {"HOOD-M": 20}, date(2027, 1, 20), actor="owner")
        launch_order(s, running, actor="owner")
        cut = create_order(s, shop, hoodie, {"HOOD-S": 12}, date(2027, 1, 25), actor="owner")
        launch_order(s, cut, actor="owner")
        s.flush()
        for card in cutting_cards(s, cut):
            card.status = CardStatus.DONE
        if machines:
            first = add_machine(s, "Assembleuse 1", sewing.id, actor="owner")
            add_machine(s, "Assembleuse 2", sewing.id, actor="owner")
            place_worker(s, first, find_worker(s, "C01"), actor="owner")
        if waiting_plan:
            other = create_order(s, shop, hoodie, {"HOOD-S": 8}, date(2027, 1, 29), actor="owner")
            launch_order(s, other, actor="owner")
            s.add(ChatMessage(at=NOW, author=ChatAuthor.OWNER, text=ASKED, screen=screen))
            s.flush()
            plan_without_agent(s, at=NOW, min_batches=5, actor="owner", locale="fr")
        message = ChatMessage(at=NOW, author=ChatAuthor.OWNER, text=text, screen=screen)
        s.add(message)
        s.commit()
        messages = conversation(s, message, at=NOW, locale="fr")
    try:
        tools = ChatToolbox(factory, shop, at=NOW, min_batches=5, locale="fr", batch_size=10)
        yield tools, messages
    finally:
        engine.dispose()


def ask_chat(
    client: AgentClient,
    text: str,
    screen: str,
    *,
    model: str,
    max_steps: int,
    waiting_plan: bool = False,
    machines: bool = False,
) -> tuple[ChatTurn, ChatOutput | None]:
    with toolbox(text, screen, waiting_plan=waiting_plan, machines=machines) as (tools, messages):
        turn = run_chat(client, tools, messages, model=model, max_steps=max_steps)
    if turn.answer is None:
        return turn, None
    card = None
    if tools.draft is not None:
        # Sans le plan du lot : le code le calcule, il n'est pas noté ici.
        payload = tools.draft.model_dump(mode="json", exclude={"result"})
        card = ChatCardOutput(kind=kind_of(tools.draft).value, payload=payload)
    request = tools.plan_request
    return turn, ChatOutput(
        answer=turn.answer,
        card=card,
        plan_requested=request is not None,
        wish=request.wish if isinstance(request, PlanRefusal) else None,
    )
