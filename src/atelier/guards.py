"""Garde par défaut des routes (ADR 0034 point 2, tâches 6.1 et 6.2b).

Une dépendance globale exige la propriétaire ; seuls les couples (méthode, chemin) de
`PUBLIC_ROUTES` et les montages de `PUBLIC_MOUNTS` restent ouverts. Un oubli ferme une
route au lieu de l'ouvrir. Sans mot de passe défini, tout est refusé (503) sauf `/health`.
"""

from typing import Final

from fastapi import Request

from atelier.auth import PasswordError, find_session, owner_password_hash

# Seule liste des routes ouvertes sans connexion (postes de l'atelier et santé), par couple
# (méthode, chemin) : un `POST` ajouté sur un chemin public `GET` reste fermé.
PUBLIC_ROUTES: Final[frozenset[tuple[str, str]]] = frozenset(
    {
        ("GET", "/pointage"),
        ("POST", "/pointage"),
        ("GET", "/grand-ecran"),
        ("GET", "/connexion"),
        ("POST", "/connexion"),
        ("GET", "/health"),
    }
)
# Montages publics (fichiers statiques), sans méthode déclarée.
PUBLIC_MOUNTS: Final[frozenset[str]] = frozenset({"/static"})
# Seule route ouverte même sans mot de passe défini (supervision).
ALWAYS_OPEN: Final[frozenset[tuple[str, str]]] = frozenset({("GET", "/health")})
COOKIE_NAME: Final[str] = "atelier_session"


class NoPasswordError(Exception):
    """Aucun mot de passe de la propriétaire défini : `key` est la clé du message (503)."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


class OwnerRequiredError(Exception):
    """Route de la propriétaire sans session valable : 303 vers `/connexion` (htmx : 401)."""

    def __init__(self, next_url: str) -> None:
        super().__init__(next_url)
        self.next_url = next_url


def _route_key(request: Request) -> tuple[str, str]:
    route = request.scope.get("route")
    return request.method, getattr(route, "path", request.url.path)


def is_public(request: Request) -> bool:
    return _route_key(request) in PUBLIC_ROUTES


def require_owner(request: Request) -> None:
    """Dépendance globale « propriétaire exigée »."""
    key = _route_key(request)
    if key in ALWAYS_OPEN:
        return
    with request.app.state.session_factory() as db:
        try:
            defined = owner_password_hash(db) is not None
        except PasswordError as exc:
            raise NoPasswordError(exc.key) from None
        if not defined:
            raise NoPasswordError("auth.error.no_password")
        if key in PUBLIC_ROUTES:
            return
        token = request.cookies.get(COOKIE_NAME)
        if token and find_session(db, token) is not None:
            return
    target = request.url.path
    if request.method == "GET" and request.url.query:
        target = f"{target}?{request.url.query}"
    raise OwnerRequiredError(target)
