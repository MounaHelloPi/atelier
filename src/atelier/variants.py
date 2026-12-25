"""Couleur et taille d'une pièce, lues dans sa référence de boutique (« …-COULEUR-TAILLE »).

La propriétaire choisit dans une liste ou lit « Bleu, taille 48 » : elle n'écrit une référence que
si l'article est déjà vendu dans la boutique. Le contrat ne donne pas la liste des références de la
boutique (ADR 0018) : l'atelier déduit la référence des pièces déjà faites, ou du nom de l'article
s'il est nouveau. La boutique peut ne pas la connaître encore (ADR 0064).
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy.orm import Session

from atelier.i18n import load_catalog, translate
from atelier.models import Article, Variant

# Proposées même si l'atelier ne les a jamais faites ; nom affiché : `color.<code>` au catalogue.
USUAL_COLORS = (
    *("BLANC", "NOIR", "GRIS", "BLEU", "NUIT", "ROUGE"),
    *("ROSE", "VERT", "JAUNE", "BEIGE", "MARRON"),
)
USUAL_SIZES = tuple(str(size) for size in range(36, 57, 2))
SKU_LENGTH = 64
_NAME_LENGTH = 30  # début d'une référence tirée du nom de l'article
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


def _prefixes(skus: Iterable[str]) -> set[str]:
    return {r.prefix for sku in skus if (r := read_reference(sku))}


def _prefix_from_name(session: Session, article: Article) -> str:
    """« Pantalon large » -> « PANTALON-LARGE » ; le numéro de l'article s'ajoute si un autre
    article a déjà ce début, ou si le nom ne s'écrit pas en lettres latines."""
    words = [part for word in article.name.split() if (part := sku_part(word))]
    name = "-".join(words)[:_NAME_LENGTH].strip("-")
    if not name:
        return f"ARTICLE-{article.id}"
    others = session.query(Variant.sku).filter(
        Variant.article_id != article.id, Variant.sku.startswith(f"{name}-", autoescape=True)
    )
    return f"{name}-{article.id}" if name in _prefixes(sku for (sku,) in others) else name


def article_prefixes(session: Session, article: Article, typed: Iterable[str] = ()) -> set[str]:
    """Débuts de référence d'un article : ceux de ses pièces déjà faites et des références
    écrites à l'écran ; à défaut, son nom."""
    known = [sku for (sku,) in session.query(Variant.sku).filter_by(article_id=article.id)]
    return _prefixes([*known, *typed]) or {_prefix_from_name(session, article)}


def possible_skus(prefixes: Iterable[str], color: str, size: str) -> list[str]:
    """Références d'une couleur et d'une taille d'un article."""
    return [f"{prefix}-{color}-{size}" for prefix in sorted(prefixes)]


def in_prefixes(sku: str, prefixes: set[str]) -> bool:
    """La référence est-elle bien formée, et d'un de ces articles ?"""
    found = read_reference(sku)
    return (
        found is not None
        and found.prefix in prefixes
        and sku_part(found.color) == found.color
        and sku_part(found.size) == found.size
        and len(sku) <= SKU_LENGTH
    )
