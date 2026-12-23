"""Dessin d'un article, choisi d'après son nom. Il décore : le nom reste toujours écrit à côté."""

import unicodedata

# Mots du nom de l'article (sans accent) et forme dessinée (`_garment.html`).
_SHAPES = {
    "jacket": ("veste", "blouson", "manteau"),
    "hoodie": ("hoodie", "sweat", "pull"),
    "trousers": ("pantalon", "jean", "short"),
}
OTHER = "shirt"


def garment(article_name: str) -> str:
    plain = unicodedata.normalize("NFKD", article_name.casefold())
    words = "".join(c for c in plain if not unicodedata.combining(c)).split()
    for shape, known in _SHAPES.items():
        if any(word.startswith(known) for word in words):
            return shape
    return OTHER
