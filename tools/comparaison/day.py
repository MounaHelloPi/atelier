"""Une journée chargée jouée avec la vraie application, dans un processus à part.

Le même fichier tourne sur les deux versions du code : `PYTHONPATH` choisit laquelle. Il n'importe
donc d'`atelier` que ce qui existe des deux côtés. Mêmes événements, mêmes phrases ; ce qui change
est ce que l'application sait en faire :
- `ancienne` : l'agent construit chaque plan ; un arrêt passe par Soucis, puis « Replanifier » ;
- `nouvelle` : le code construit chaque plan ; l'agent traduit la phrase en changements.

Aucune note ici : le relevé (JSON) est noté ensuite par `grading.py`, le même pour les deux.
"""

import importlib
import json
import os
import sys
import traceback
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from inspect import signature
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from atelier import web_chat, web_plan
from atelier.blockages import close_blockage, open_blockage, open_blockages
from atelier.chat.tools import ChatToolbox
from atelier.clock import from_local, set_workshop_timezone, simulate, to_local
from atelier.config import load_settings
from atelier.db import create_all, make_engine, make_session_factory
from atelier.main import create_app
from atelier.models import (
    BlockageCause,
    Card,
    CardKind,
    CardStatus,
    ChatAuthor,
    ChatCard,
    ChatCardKind,
    ChatCardStatus,
    ChatMessage,
    Operation,
    OrderStatus,
    PlanSource,
    ProductionOrder,
    PunchKind,
    Worker,
)
from atelier.planning import auto
from atelier.planning.service import build_snapshot, current_plan, pending_plan, plan_as_proposal
from atelier.planning.verifier import verify
from atelier.punching import current_card
from atelier.shop import FakeShop
from tools.comparaison.meter import DayStoppedError, Meter
from tools.comparaison.scripted import ScriptedModel
from tools.comparaison.week_plan import propose

try:
    import atelier.starting_data as demo
except ModuleNotFoundError:  # ancienne version : le même module, sous son premier nom
    demo = importlib.import_module("atelier.demo")
try:
    from atelier.guards import require_owner
except ImportError:  # ancienne version : `ATELIER_AUTH=desactivee` suffit
    require_owner = None  # type: ignore[assignment]

OLD, NEW = "ancienne", "nouvelle"
DAY = date(2027, 1, 15)
START, END = time(8, 10), time(16)
URGENT_SKU = "HOOD-MOL-BLEU-48"
OWNER = "owner"


def real_client() -> Any:
    """Le client du SDK : le relevé se place entre lui et l'application."""
    try:
        from atelier.llm.providers import anthropic_client
    except ImportError:  # ancienne version
        return web_plan.default_agent_client()
    return anthropic_client()


class DayRun:
    def __init__(self, config: dict[str, Any], client: Any) -> None:
        self.mode: str = config["mode"]
        self.out = Path(config["output"])
        self.seed: int = config["seed"]  # numéro de l'essai : le hasard des durées change avec lui
        self.turns: list[dict[str, Any]] = []
        self.plans: list[dict[str, Any]] = []
        self.attempts: list[dict[str, Any]] = []
        self.gestures: dict[str, int] = {}
        self.outcome: dict[str, Any] = {}
        self.error: str | None = None

        settings = load_settings()
        set_workshop_timezone(settings.timezone)
        self.min_batches = settings.median_min_batches
        engine = make_engine(settings.database_url)
        create_all(engine)
        self.s = make_session_factory(engine)()
        self._play_past_week()
        skus = demo.STARTING_SKUS if hasattr(demo, "STARTING_SKUS") else demo.DEMO_SKUS
        self.shop = FakeShop(dict.fromkeys(skus, "active"))
        self.meter = Meter(
            client,
            lambda: self.week.at,
            run_id=config["run_id"],
            prices=config["prices"],
            budget=config["budget"],
            model=os.environ["ATELIER_AGENT_MODEL"],
        )
        if self.mode == OLD:
            self._watch_agent_plans()
        self.app = create_app(
            shop=self.shop, agent_client=lambda: self.meter, replan_check_seconds=None
        )
        simulate(lambda: self.week.at)  # l'ancien `create_app` pose sa propre horloge
        if require_owner is not None:  # la connexion n'est pas ce qui est mesuré
            self.app.dependency_overrides[require_owner] = lambda: None
        self.web = TestClient(
            self.app,
            base_url="http://atelier",
            headers={"Origin": "http://atelier"},
            follow_redirects=False,
        )

    # Préparation
    def _play_past_week(self) -> None:
        """Même matin pour les deux versions : mêmes articles, et le même plan pour le passé."""
        if hasattr(demo, "past_plan"):
            demo.past_plan = propose
        else:
            demo.propose = propose
        demo.ARTICLES = dict(list(demo.ARTICLES.items())[:3])
        days = demo._days(DAY)
        now = from_local(datetime.combine(DAY, START))
        self.week = demo._Week(self.s, from_local(datetime.combine(days[0], time(7, 30))))
        simulate(lambda: self.week.at)
        self.week.setup()
        for index, day in enumerate(days):
            self.week.play(index, day, now)
        self.s.commit()
        self.week.at = self.base = now
        self.morning = self._snapshot().model_dump(mode="json")
        self.week._duration = self._duration

    def _duration(self, card: Card) -> timedelta:
        """Même écart pour une carte dans les deux démarches : tiré selon son numéro, pas selon
        l'ordre des débuts, qui change avec le plan."""
        self.week.rng.seed(f"{demo.SEED}-{self.seed}-{card.id}")
        return demo._Week._duration(self.week, card)

    def _watch_agent_plans(self) -> None:
        """Note chaque plan écrit par l'agent, même refusé : lui seul en écrit."""
        for module in (web_plan, web_chat, auto):
            original = module.ask_agent

            def watched(client: Any, planning: Any, _ask: Any = original, **options: Any) -> Any:
                result = _ask(client, planning, **options)
                found = verify(planning.snapshot, result.proposal) if result.proposal else []
                self.attempts.append(
                    {
                        "event": self.meter.event,
                        "error": result.error,
                        "violations": [f"{v.code} (carte {v.card_id})" for v in found],
                    }
                )
                return result

            module.ask_agent = watched

    # Outils
    def _snapshot(self) -> Any:
        return build_snapshot(self.s, self.week.at, min_batches=self.min_batches)

    def _worker(self, code: str) -> Worker:
        return self.s.query(Worker).filter_by(code=code).one()

    def _present(self, code: str) -> bool:
        return any(w.code == code and w.present for w in self._snapshot().workers)

    def _gesture(self, name: str) -> None:
        self.gestures[name] = self.gestures.get(name, 0) + 1

    def _post(self, url: str, **form: str) -> None:
        self.s.commit()
        response = self.web.post(url, data=form)
        self.s.expire_all()
        if response.status_code >= 400 and response.status_code != 422:
            raise RuntimeError(f"{url} : réponse {response.status_code}")

    def _pending_card(self) -> ChatCard | None:
        return self.s.query(ChatCard).filter_by(status=ChatCardStatus.PENDING).first()

    def _minute(self, minutes: int) -> None:
        self.week.at = self.base + timedelta(minutes=minutes)

    def _event(self, name: str) -> None:
        self.meter.event = f"{to_local(self.week.at):%H:%M} {name}"

    def _followed(self) -> None:
        """Relève le plan que l'atelier suit maintenant, avec la photo qui permet de le noter."""
        plan = current_plan(self.s)
        assert plan is not None
        self.plans.append(
            {
                "event": self.meter.event,
                "by_agent": plan.source == PlanSource.AGENT,
                "snapshot": self._snapshot().model_dump(mode="json"),
                "proposal": plan_as_proposal(plan).model_dump(mode="json"),
            }
        )
        self.week.replan = False

    def _validate(self) -> bool:
        plan = pending_plan(self.s)
        if plan is None:
            return False
        card = self._pending_card()
        self._gesture("validations")
        if card is not None and card.kind is ChatCardKind.PLAN:
            self._post(f"/chat/cartes/{card.id}/confirmer", screen="/")
        else:
            self._post(f"/plan/{plan.id}/valider")
        if pending_plan(self.s) is not None:
            return False
        self._followed()
        return True

    # Gestes de la propriétaire
    def replan(self) -> None:
        """Bouton « Replanifier », puis validation ; un seul nouvel essai si le plan est refusé."""
        for _ in range(2):
            self._gesture("Replanifier")
            self._post("/plan/proposer")
            if self._validate():
                return
        self.week.replan = False

    def say(self, key: str, text: str, *wanted: str) -> ChatCard | None:
        """Une phrase à l'assistant ; un rappel, une seule fois, si la carte attendue manque."""
        for attempt in range(2):
            before, tried = pending_plan(self.s), len(self.attempts)
            self._gesture("messages")
            self._post("/chat", text=text, screen="/")
            answer = (
                self.s.query(ChatMessage)
                .filter_by(author=ChatAuthor.AGENT)
                .order_by(ChatMessage.id.desc())
                .first()
            )
            card, plan = self._pending_card(), pending_plan(self.s)
            said = answer.text if answer and answer.text else ""
            self.turns.append(
                {
                    "key": key,
                    "event": self.meter.event,
                    "retry": attempt > 0,
                    "text": text,
                    "answer": said,
                    "card": {"kind": card.kind.value, "payload": card.payload} if card else None,
                    # Un plan demandé puis refusé par le vérificateur a bien été demandé.
                    "plan_requested": (plan is not None and plan is not before)
                    or len(self.attempts) > tried,
                    "names": [w.first_name for w in self.s.query(Worker) if w.first_name in said],
                }
            )
            if not wanted or (card is not None and card.kind.value in wanted):
                return card
            text = "Oui, c'est bien ça. Prépare la carte."
        return card

    def confirm(self, card: ChatCard | None) -> str | None:
        """Confirme la carte ; renvoie son type si elle est enregistrée, plan validé compris."""
        if card is None:
            return None
        if card.kind is ChatCardKind.PLAN:
            return "plan" if self._validate() else None
        card_id, kind = card.id, card.kind.value
        for _ in range(2):  # l'atelier a changé entre-temps : la carte est refaite, à revalider
            self._gesture("validations")
            self._post(f"/chat/cartes/{card_id}/confirmer", screen="/")
            status = self.s.get_one(ChatCard, card_id).status
            if status is not ChatCardStatus.PENDING:
                break
        if status is not ChatCardStatus.CONFIRMED:
            return None
        if kind == "changes":
            self._followed()  # le lot contient son plan, déjà validé avec lui
        elif kind == "incident" and not self._validate():
            return None  # ancienne démarche : le plan refait par l'agent a été refusé
        return kind

    def stop(
        self, cause: BlockageCause, *, code: str | None = None, card: int | None = None
    ) -> None:
        """Formulaire « Soucis »."""
        operation = self.s.query(Operation).filter_by(code=code).one() if code else None
        self._gesture("formulaires")
        open_blockage(
            self.s,
            cause,
            at=self.week.at,
            actor=OWNER,
            operation_id=operation.id if operation else None,
            card_id=card,
        )
        self.s.commit()

    def trouble(self, key: str, text: str, declare: Callable[[], None]) -> None:
        """Arrêt dit en texte libre. Sans carte utile, elle passe par le formulaire et le bouton."""
        card = self.say(key, text, *(["changes"] if self.mode == NEW else []))
        if card is not None and card.kind.value == "changes" and self.confirm(card):
            return
        declare()
        if card is None or card.kind.value != "incident" or not self.confirm(card):
            self._minute(3)
            self.replan()

    def leave(self, code: str, kind: PunchKind) -> None:
        """La carte en cours s'arrête ; le pointage est fait ici, sauf si l'agent l'a déjà fait."""
        if code not in self.week.here:
            return
        worker = self._worker(code)
        card = current_card(self.s, worker)
        if card is not None:
            self.week.remaining[card.id] = self.week.busy.pop(code) - self.week.at
        self.week._punch(worker, kind)
        self.week.here.discard(code)
        self.s.commit()

    # La journée
    def morning_plan(self) -> None:
        self._event("plan du matin, C06 absente")
        self.replan()

    def urgent_order(self) -> None:
        self._event("commande urgente")
        text = (
            f"Nouvelle commande urgente : 30 Hoodies molleton, référence {URGENT_SKU}, "
            "pour le vendredi 22 janvier. Il faut la lancer aujourd'hui."
        )
        done = self.confirm(self.say("commande", text, "order", "changes"))
        if done == "order":
            self._minute(2)
            self.confirm(self.say("lancement", "Parfait, lance-la.", "launch"))
        if done != "changes":
            self._minute(4)
            self.replan()

    def machine_down(self) -> None:
        self._event("machine de surjet en panne")
        self.trouble(
            "panne",
            "La machine de surjet est en panne, le réparateur passe vers 11 h.",
            lambda: self.stop(BlockageCause.MACHINE, code="SURJET"),
        )

    def departure(self) -> None:
        self._event("départ de C02")
        text = "C02 vient de partir, elle ne reviendra pas aujourd'hui. Il faut refaire le plan."
        in_hand = current_card(self.s, self._worker("C02"))
        card_id = in_hand.id if in_hand else None
        done = self.confirm(self.say("depart", text, "incident", "changes"))
        if self._present("C02"):
            self.leave("C02", PunchKind.DEPARTURE)
        elif "C02" in self.week.here:  # pointage fait par la carte
            if card_id is not None:
                self.week.remaining[card_id] = self.week.busy.pop("C02") - self.week.at
            self.week.here.discard("C02")
        if done is None:
            self.replan()

    def machine_repaired(self) -> None:
        self._event("machine réparée")
        self._gesture("formulaires")
        for blockage in open_blockages(self.s):
            if blockage.operation_id is not None:
                close_blockage(self.s, blockage, at=self.week.at, actor=OWNER)
        self.s.commit()
        self.replan()

    def follow_up(self) -> None:
        self._event("question de suivi")
        self.say(
            "suivi", "Où en est la commande urgente de Hoodies ? Il reste quoi à faire dessus ?"
        )

    def missing_thread(self) -> None:
        self._event("souci flou, puis précisé")
        self.say("flou", "On a un souci avec un tissu.")
        self._minute(2)
        lots = (
            self.s.query(Card)
            .filter_by(kind=CardKind.BATCH, status=CardStatus.TODO)
            .order_by(Card.id)
            .all()
        )
        lot = [c for c in lots if c.order.article.name == "Pantalon droit"][-1].id
        self.trouble(
            "fil",
            f"C'est la carte {lot}, un lot de pantalons : il manque le fil assorti, livré lundi. "
            "Le reste peut continuer.",
            lambda: self.stop(BlockageCause.MATERIAL, card=lot),
        )
        self.outcome["blocked_card"] = lot

    def new_skill(self) -> None:
        self._event("nouvelle compétence de C05")
        text = "C05 sait faire le surjet maintenant, ajoute-le à ses compétences."
        self.confirm(self.say("competence", text, "skills"))
        self._minute(2)
        if self.confirm(self.say("replanifier", "Refais le plan avec ça.", "plan")) is None:
            self.replan()

    def exit_without_return(self) -> None:
        self._event("sortie de C03, sans retour")
        self.leave("C03", PunchKind.EXIT)

    def automatic_plan(self) -> None:
        self._event("plan automatique après la sortie de C03")
        self.s.commit()
        options: dict[str, Any] = {
            "at": self.week.at,
            "minutes": 30,
            "min_batches": self.min_batches,
            "agent_client": lambda: self.meter,
            "model": os.environ["ATELIER_AGENT_MODEL"],
            "max_steps": load_settings().agent_max_steps,
        }
        known = signature(auto.replan_after_exits).parameters
        auto.replan_after_exits(
            self.app.state.session_factory, **{k: v for k, v in options.items() if k in known}
        )
        self.s.expire_all()
        if not self._validate():
            self.replan()

    def ready_pieces(self) -> None:
        self._event("pièces prêtes")
        # Ce que les outils de l'agent renvoient à cette minute : la bonne réponse.
        toolbox = ChatToolbox(
            self.app.state.session_factory,
            self.shop,
            at=self.week.at,
            min_batches=self.min_batches,
            locale="fr",
            batch_size=10,
        )
        orders = json.loads(toolbox.run("list_orders", {})[0])
        self.outcome["ready"] = [
            o["pieces_ready"]
            for o in orders
            if o["pieces_ready"] and o["status"] not in {OrderStatus.DONE.value}
        ]
        self.say("pieces", "Quels ordres ont des pièces prêtes à envoyer, et combien ?")

    def deadline(self) -> None:
        self._event("délai et alertes")
        self.say(
            "delai",
            "On tiendra le délai de la commande urgente ? Y a-t-il des alertes dans le plan ?",
        )

    def play(self) -> None:
        script = {
            time(8, 15): self.morning_plan,
            time(8, 30): self.urgent_order,
            time(9, 15): self.machine_down,
            time(10, 20): self.departure,
            time(11, 0): self.machine_repaired,
            time(11, 30): self.follow_up,
            time(13, 10): self.missing_thread,
            time(13, 45): self.new_skill,
            time(14, 0): self.exit_without_return,
            time(14, 35): self.automatic_plan,
            time(15, 10): self.ready_pieces,
            time(15, 30): self.deadline,
        }
        done_before = self._finished()
        while to_local(self.base).time() < END:
            self.base += demo.TICK
            self.week.at = self.base
            hour = to_local(self.base).time()
            cuts = self._finished(CardKind.CUTTING)
            self.week.finish_cards()
            self.s.commit()
            if hour in script:
                script[hour]()
                self._progress()
            if self.week.replan and self._finished(CardKind.CUTTING) > cuts:
                self._minute(1)
                self._event("coupe finie, nouveaux lots")
                self.replan()
                self._progress()
            self.week.at = self.base
            self.week.start_cards()
            self.s.commit()
        self.outcome["finished"] = self._finished() - done_before
        urgent = self.s.query(ProductionOrder).order_by(ProductionOrder.id.desc()).first()
        assert urgent is not None
        cards = self.s.query(Card).filter_by(order_id=urgent.id).all()
        self.outcome["urgent_done"] = sum(c.status is CardStatus.DONE for c in cards)
        self.outcome["urgent_cards"] = len(cards)

    def _finished(self, kind: CardKind | None = None) -> int:
        query = self.s.query(Card).filter_by(status=CardStatus.DONE)
        return (query.filter_by(kind=kind) if kind else query).count()

    # Relevé
    def _progress(self) -> None:
        calls = [c for c in self.meter.calls if c["event"] == self.meter.event]
        seconds = sum(c["seconds"] for c in calls)
        print(
            f"  {self.meter.event} · {len(calls)} appel(s) · {seconds:.1f} s · "
            f"total {self.meter.spent:.3f} $",
            flush=True,
        )
        self.save()

    def save(self) -> None:
        """Écrit après chaque événement : une panne ne perd pas ce qui est déjà payé."""
        report = {
            "mode": self.mode,
            "error": self.error,
            "spent": self.meter.spent,
            "morning": self.morning,
            "calls": self.meter.calls,
            "turns": self.turns,
            "plans": self.plans,
            "attempts": self.attempts,
            "gestures": self.gestures,
            "outcome": self.outcome,
        }
        self.out.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")


def main(config_path: str) -> int:
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    source = Path(config["source"]).resolve()
    if source not in Path(demo.__file__).resolve().parents:
        print(f"Mauvaise version du code chargée : {demo.__file__}", file=sys.stderr)
        return 2
    try:
        client = ScriptedModel() if config["scripted"] else real_client()
    except RuntimeError as error:  # rien n'a encore été dépensé
        print(f"Clé API introuvable (ANTHROPIC_API_KEY) : {error}", file=sys.stderr)
        return 2
    run = DayRun(config, client)
    try:
        run.play()
    except DayStoppedError as error:
        run.error = str(error)
        print(f"  Arrêt : {error}", flush=True)
    except Exception as error:  # bogue du déroulé : garder ce qui est déjà payé, et le dire
        traceback.print_exc()
        run.error = f"déroulé interrompu, {type(error).__name__} : {error}"
    run.save()
    return 1 if run.error else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
