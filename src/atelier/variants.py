"""Couleur et taille d'une pièce, lues dans sa référence de boutique (« …-COULEUR-TAILLE »).

La propriétaire choisit dans une liste ou lit « Bleu, taille 48 » : elle n'écrit une référence que
pour la toute première pièce d'un article. Le contrat ne donne pas la liste des références de la
boutique (ADR 0018) : l'atelier déduit la référence, et la boutique la vérifie toujours.
"""

import unicodedata
from dataclasses import dataclass

from sqlalchemy.orm import Session

from atelier.i18n import load_catalog, translate
from atelier.models import Variant

# Proposées même si l'atelier ne les a jamais faites ; nom affiché : `color.<code>` au catalogue.
USUAL_COLORS = (
    *("BLANC", "NOIR", "GRIS", "BLEU", "NUIT", "ROUGE"),
    *("ROSE", "VERT", "JAUNE", "BEIGE", "MARRON"),
)
USUAL_SIZES = tuple(str(size) for size in range(36, 57, 2))
_LETTER_SIZES = ("XS", "S", "M", "L", "XL", "XXL", "XXXL")


@dataclass(frozen=True)
class Reference:
    prefix: str  # l'article, dans la référence de la boutique
    color: str
    size: str


def sku_part(text: str) -> str:
    """« Écru » -> « ECRU », comme dans une référence."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "".join(c for c in plain.upper() if c.isalnum())


def read_reference(sku: str) -> Reference | None:
    """None si la référence ne finit pas par une couleur et une taille."""
    parts = sku.rsplit("-", 2)
    return Reference(*parts) if len(parts) == 3 and all(parts) else None


def color_name(color: str, locale: str) -> str:
    key = f"color.{color}"
    return translate(locale, key) if key in load_catalog(locale) else color.capitalize()


def piece_name(color: str, size: str, locale: str) -> str:
    return translate(locale, "variant.name", color=color_name(color, locale), size=size)


def variant_name(sku: str, locale: str) -> str:
    """« Bleu, taille 48 », ou la référence telle quelle si elle n'a pas cette forme."""
    found = read_reference(sku)
    return piece_name(found.color, found.size, locale) if found else sku


def _size_rank(size: str) -> tuple[int, int, str]:
    if size.isdecimal():
        return (0, int(size), size)
    if size in _LETTER_SIZES:
        return (1, _LETTER_SIZES.index(size), size)
    return (2, 0, size)


def variant_choices(session: Session, locale: str) -> dict[str, list[tuple[str, str]]]:
    """Couleurs (code, nom) et tailles proposées : les habituelles et celles de l'atelier."""
    known = [r for (sku,) in session.query(Variant.sku) if (r := read_reference(sku))]
    colors = {code: color_name(code, locale) for code in USUAL_COLORS}
    colors |= {r.color: color_name(r.color, locale) for r in known}
    sizes = {*USUAL_SIZES, *(r.size for r in known)}
    return {
        "colors": sorted(colors.items(), key=lambda c: sku_part(c[1])),
        "sizes": [(size, size) for size in sorted(sizes, key=_size_rank)],
    }


def possible_skus(skus: list[str], color: str, size: str) -> list[str]:
    """Références d'une couleur et d'une taille, bâties sur celles de l'article."""
    prefixes = {r.prefix for sku in skus if (r := read_reference(sku))}
    return [f"{prefix}-{color}-{size}" for prefix in sorted(prefixes)]
