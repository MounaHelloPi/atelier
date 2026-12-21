"""Garde par défaut des routes (ADR 0034 point 2, tâche 6.1).

Une dépendance globale exige la propriétaire ; seuls les couples (méthode, chemin) de
`PUBLIC_ROUTES` et les montages de `PUBLIC_MOUNTS` restent ouverts. Un oubli ferme une
route au lieu de l'ouvrir. La garde reste inactive (`GUARD_ACTIVE`) jusqu'à la tâche
6.2b, qui apporte la connexion et la session.
"""

from typing import Final

from fastapi import Request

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
# Routes publiques prévues mais pas encore déclarées (tâche 6.2b).
PLANNED_PUBLIC_ROUTES: Final[frozenset[tuple[str, str]]] = frozenset(
    {("GET", "/connexion"), ("POST", "/connexion")}
)

# Interrupteur interne : passe à True avec la tâche 6.2b (connexion et session).
GUARD_ACTIVE: Final[bool] = False


def is_public(request: Request) -> bool:
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    return (request.method, path) in PUBLIC_ROUTES


def require_owner(request: Request) -> None:
    """Dépendance globale « propriétaire exigée ». Inactive jusqu'à la tâche 6.2b."""
    if not GUARD_ACTIVE or is_public(request):
        return
    raise NotImplementedError("owner session check arrives with task 6.2b")
