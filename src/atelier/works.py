"""Travaux proposés dans les formulaires : ceux de l'atelier, et les travaux courants de la
confection, même si l'atelier est neuf (tâche 8.16). Un travail courant n'est enregistré que le
jour où il sert : une liste proposée ne remplit pas la base."""

from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy.orm import Session

from atelier.day import ensure_operation, same_name, split_names
from atelier.i18n import translate
from atelier.models import Event, Operation
from atelier.orders import StepInput
from atelier.web_forms import FormError, rows, seconds_from_minutes

USUAL = ("work.assembly", "work.overlock", "work.embroidery", "work.finishing")
Form = dict[str, list[str]]


@dataclass(frozen=True)
class Work:
    """`value` : ce que le formulaire renvoie, le numéro de l'opération ou la clé du catalogue."""

    value: str
    name: str


def work_choices(session: Session, locale: str) -> list[Work]:
    """Travaux courants d'abord, dans l'ordre de fabrication, puis les autres de l'atelier. Un
    travail courant que la propriétaire a renommé n'est pas proposé une seconde fois."""
    known = session.query(Operation).order_by(Operation.id).all()
    renamed = {
        event.payload["before"]: event.entity_id
        for event in session.query(Event).filter_by(kind="operation.renamed").order_by(Event.id)
    }
    choices, listed = [], set()
    for key in USUAL:
        name = translate(locale, key)
        found = next((op for op in known if same_name(op.name, name)), None)
        if found is None:
            old = {pk for before, pk in renamed.items() if same_name(before, name)}
            found = next((op for op in known if op.id in old), None)
        choices.append(Work(str(found.id), found.name) if found else Work(key, name))
        if found:
            listed.add(found.id)
    return choices + [Work(str(op.id), op.name) for op in known if op.id not in listed]


def operation_of(session: Session, value: str, locale: str, *, actor: str) -> int:
    """Numéro de l'opération choisie, créée si c'est un travail courant encore jamais utilisé.
    ValueError si la valeur ne vient pas de la liste."""
    if value in USUAL:
        return ensure_operation(session, translate(locale, value), actor=actor).id
    if session.get(Operation, int(value)) is None:
        raise ValueError(value)
    return int(value)


def read_works(session: Session, form: Form, locale: str, *, actor: str) -> list[StepInput]:
    """« Par quels travaux passe-t-il ? » : minutes vides ou à zéro, l'article n'y passe pas."""
    steps = []
    for value, new_name, minutes in rows(form, "operation_id", "new_operation", "minutes"):
        value, new_name, minutes = value.strip(), new_name.strip(), minutes.strip()
        if minutes in {"", "0"} and not new_name:
            continue
        # Une ligne est un travail de la liste, ou un nouveau : jamais les deux, jamais aucun.
        if bool(value) == bool(new_name):
            raise FormError("day.error.step")
        if len(split_names(new_name)) > 1:  # un seul nombre de minutes pour deux travaux
            raise FormError("day.error.one_work")
        try:
            seconds = seconds_from_minutes(minutes)
            operation_id = (
                operation_of(session, value, locale, actor=actor)
                if value
                else ensure_operation(session, new_name, actor=actor).id
            )
            steps.append(StepInput(operation_id=operation_id, estimated_seconds_per_piece=seconds))
        except (ValueError, ValidationError) as exc:
            raise FormError("day.error.step") from exc
    if not steps:
        raise FormError("day.error.no_step")
    return steps


def typed_works(session: Session, form: Form | None, locale: str) -> dict[str, object]:
    """Lignes du formulaire `_works.html`, avec la saisie refusée remise à sa place."""
    typed = list(
        zip(
            *((form or {}).get(n, []) for n in ("operation_id", "new_operation", "minutes")),
            strict=False,
        )
    )
    minutes = {value: number for value, _, number in typed if value}
    other = next(((name, number) for value, name, number in typed if not value), ("", ""))
    return {
        "works": [(w, minutes.get(w.value, "")) for w in work_choices(session, locale)],
        "other_work": other,
    }
