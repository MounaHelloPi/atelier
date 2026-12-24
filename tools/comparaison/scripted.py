"""Faux modèle de l'essai à blanc : vérifie le déroulé des deux démarches, sans clé ni dépense.

Ses réponses et ses tokens sont inventés : ils ne disent rien de la qualité ni du coût réels.
"""

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from atelier.planning.schemas import Snapshot
from tools.comparaison.week_plan import propose


def _use(index: int, name: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"type": "tool_use", "id": f"toolu_{index}_{name}", "name": name, "input": payload or {}}


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


class ScriptedModel:
    def __init__(self) -> None:
        self.count = 0

    @property
    def messages(self) -> "ScriptedModel":
        return self

    def create(self, **request: Any) -> Any:
        self.count += 1
        names = {t["name"] for t in request["tools"]}
        messages = request["messages"]
        answer = self._plan if "submit_plan" in names else self._chat
        content = answer(messages, names)
        uses = any(b["type"] == "tool_use" for b in content)
        size = len(json.dumps([request["system"], request["tools"], messages], default=str))
        usage = SimpleNamespace(
            input_tokens=size // 4, output_tokens=len(json.dumps(content, default=str)) // 4
        )
        return SimpleNamespace(
            content=content, stop_reason="tool_use" if uses else "end_turn", usage=usage
        )

    def _plan(self, messages: list[dict[str, Any]], names: set[str]) -> list[dict[str, Any]]:
        if len(messages) == 1:
            return [_use(self.count, "list_workers"), _use(self.count, "list_cards")]
        workers, cards = (json.loads(r["content"]) for r in messages[-1]["content"])
        for worker in workers:
            # Départ annoncé dans l'imprévu : elle garde seulement sa carte en cours.
            if worker["code"] in messages[0]["content"]:
                worker.update(operations=[], can_cut=False)
        snapshot = Snapshot.model_validate(
            {"at": datetime.now(UTC), "workers": workers, "cards": cards}
        )
        return [_use(self.count, "submit_plan", propose(snapshot).model_dump(mode="json"))]

    def _chat(self, messages: list[dict[str, Any]], names: set[str]) -> list[dict[str, Any]]:
        last = messages[-1]
        if not isinstance(last["content"], str) and last["role"] == "user":
            if any(b.get("type") == "tool_result" for b in last["content"]):
                return [_text("La carte est prête, à vous de la confirmer.")]
        said = json.dumps(last["content"], ensure_ascii=False)
        new = "propose_changes" in names

        def changes(*items: dict[str, Any]) -> list[dict[str, Any]]:
            return [_use(self.count, "propose_changes", {"changes": list(items)})]

        order = {
            "article_id": 1,
            "lines": [{"sku": "HOOD-MOL-BLEU-48", "quantity": 30}],
            "due_date": "2027-01-22",
            "urgent": True,
        }
        if "Nouvelle commande urgente" in said:
            return changes({"type": "order", **order}) if new else [_use(0, "propose_order", order)]
        if "lance-la" in said:
            return [_use(self.count, "propose_launch", {"order_id": 9})]
        if "surjet est en panne" in said and new:
            return changes(
                {"type": "blockage", "operation": "SURJET", "card_id": None, "cause": "machine"}
            )
        if "vient de partir" in said:
            if new:
                return changes({"type": "presence", "worker_code": "C02", "present": False})
            return [_use(0, "propose_incident", {"description": "C02 est partie pour la journée."})]
        if "C'est la carte" in said and new:
            card = int(said.split("C'est la carte ")[1].split(",")[0])
            return changes(
                {"type": "blockage", "operation": None, "card_id": card, "cause": "material"}
            )
        if "sait faire le surjet" in said:
            skills = {"worker_code": "C05", "add_operations": ["SURJET"]}
            return [_use(0, "propose_skills", {**skills, "remove_operations": [], "can_cut": None})]
        if "Refais le plan" in said:
            return [_use(self.count, "request_plan", {} if new else {"incident_id": None})]
        if "souci avec un tissu" in said:
            return [_text("Quel lot est arrêté ?")]
        return [_text("Déclarez ce blocage dans Soucis.")]
