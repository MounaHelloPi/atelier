"""Modèle de l'assistant choisi à l'écran « Paramètres » (ADR 0065)."""

from sqlalchemy.orm import Session

from atelier.events import record_event
from atelier.models import Setting

KEY = "assistant_model"


def chosen_model(session: Session) -> str | None:
    """None : pas de choix, le modèle réglé dans `ATELIER_AGENT_MODEL` répond."""
    chosen = session.get(Setting, KEY)
    return chosen.value if chosen else None


def choose_model(session: Session, model: str, *, actor: str) -> None:
    session.merge(Setting(key=KEY, value=model))
    record_event(
        session,
        kind="assistant.model_chosen",
        entity="setting",
        entity_id=0,
        actor=actor,
        payload={"model": model},
    )
