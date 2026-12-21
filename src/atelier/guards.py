"""Garde par défaut des routes (ADR 0034 point 2, tâche 6.1).

Une dépendance globale exige la propriétaire ; seules les routes de `PUBLIC_PATHS` restent
ouvertes. Un oubli ferme une route au lieu de l'ouvrir. La garde reste inactive
(`GUARD_ACTIVE`) jusqu'à la tâche 6.2b, qui apporte la connexion et la session.
"""

from typing import Final

from fastapi import Request

# Seule liste des routes ouvertes sans connexion (postes de l'atelier et santé).
PUBLIC_PATHS: Final[tuple[str, ...]] = (
    "/pointage",
    "/grand-ecran",
    "/connexion",
    "/health",
    "/static",
)
# Routes publiques prévues mais pas encore déclarées (tâche 6.2b).
PLANNED_PUBLIC_PATHS: Final[frozenset[str]] = frozenset({"/connexion"})

# Interrupteur interne : passe à True avec la tâche 6.2b (connexion et session).
GUARD_ACTIVE: Final[bool] = False


def is_public(request: Request) -> bool:
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    return path in PUBLIC_PATHS


def require_owner(request: Request) -> None:
    """Dépendance globale « propriétaire exigée ». Inactive jusqu'à la tâche 6.2b."""
    if not GUARD_ACTIVE or is_public(request):
        return
    raise NotImplementedError("owner session check arrives with task 6.2b")
