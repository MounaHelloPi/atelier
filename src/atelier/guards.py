"""Garde par défaut des routes (ADR 0034 point 2, tâches 6.1 et 6.2b).

Une dépendance globale exige la propriétaire ; seuls les couples (méthode, chemin) de
`PUBLIC_ROUTES` et les montages de `PUBLIC_MOUNTS` restent ouverts. Un oubli ferme une
route au lieu de l'ouvrir. Sans mot de passe défini, toutes les pages mènent à sa création
(ADR 0051).
"""

from collections.abc import Callable
from datetime import datetime
from ipaddress import ip_address
from threading import Lock
from typing import Final
from urllib.parse import urlsplit

from fastapi import Request

from atelier.auth import PasswordError, find_session, owner_password_hash, renew_session
from atelier.events import record_event

# Seule liste des routes ouvertes sans connexion (postes de l'atelier et santé), par couple
# (méthode, chemin) : un `POST` ajouté sur un chemin public `GET` reste fermé.
PUBLIC_ROUTES: Final[frozenset[tuple[str, str]]] = frozenset(
    {
        ("GET", "/pointage"),
        ("POST", "/pointage"),
        ("GET", "/grand-ecran"),
        ("GET", "/connexion"),
        ("POST", "/connexion"),
        ("GET", "/premiere-connexion"),
        ("POST", "/premiere-connexion"),
        ("GET", "/health"),
    }
)
# Postes de l'atelier : publics sur le poste, réservés à la propriétaire connectée sur internet,
# où un code d'ouvrière se devine et où les prénoms seraient lisibles par tous (ADR 0057).
WORKSHOP_ROUTES: Final[frozenset[tuple[str, str]]] = frozenset(
    {("GET", "/pointage"), ("POST", "/pointage"), ("GET", "/grand-ecran")}
)
# Montages publics (fichiers statiques), sans méthode déclarée.
PUBLIC_MOUNTS: Final[frozenset[str]] = frozenset({"/static"})
# Seule route ouverte même sans mot de passe défini (supervision).
ALWAYS_OPEN: Final[frozenset[tuple[str, str]]] = frozenset({("GET", "/health")})
# Création du premier mot de passe : ces routes se referment seules dès qu'il existe (ADR 0051).
SETUP_ROUTES: Final[frozenset[tuple[str, str]]] = frozenset(
    {("GET", "/premiere-connexion"), ("POST", "/premiere-connexion")}
)
LOCAL_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})
COOKIE_NAME: Final[str] = "atelier_session"


class UnreadablePasswordError(Exception):
    """Haché de l'environnement illisible : `key` est la clé du message (503)."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


class SetupRequiredError(Exception):
    """Aucun mot de passe : 303 vers l'écran qui le crée (htmx : 401)."""


class OwnerRequiredError(Exception):
    """Route de la propriétaire sans session valable : 303 vers `/connexion` (htmx : 401)."""

    def __init__(self, next_url: str) -> None:
        super().__init__(next_url)
        self.next_url = next_url


class OriginRefusedError(Exception):
    """POST sans `Origin` ni `Referer` du même hôte (ADR 0034 point 5) : 403."""


# Acteur des événements d'une requête sans session (le journal n'a jamais de jeton).
ANONYMOUS: Final[str] = "anonymous"


def _host_of(url: str) -> str | None:
    """`hote[:port]` d'une adresse `http` ou `https`, en minuscules ; None sinon."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return parts.netloc.lower()


def _single(request: Request, name: str) -> str | None:
    """Valeur unique de l'en-tête ; `DUPLICATE` s'il apparaît plusieurs fois."""
    values = request.headers.getlist(name)
    if len(values) > 1:
        return DUPLICATE
    return values[0] if values else None


DUPLICATE: Final[str] = "\x00duplicate"


def origin_refusal(request: Request) -> str | None:
    """Motif du refus d'un POST (`missing`, `duplicate`, `mismatch`), None s'il est accepté.

    `Origin`, sinon `Referer`, comparé à l'en-tête `Host` reçu : `hote:port` seulement, en
    minuscules (un nom d'hôte ne dépend pas de la casse), schéma `http` ou `https`. Le schéma
    n'est pas comparé, pour ne dépendre ni de `X-Forwarded-Proto` ni du réglage proxy-headers
    d'uvicorn ; deux schémas ne peuvent pas servir le même `hote:port`. `X-Forwarded-Host`
    est ignoré. `localhost:8000` et `127.0.0.1:8000` restent deux origines différentes. Un
    `Origin` présent mais étranger (ou `null`) est refusé, sans repli sur `Referer`.
    """
    host = _single(request, "host")
    origin = _single(request, "origin")
    referer = _single(request, "referer")
    if DUPLICATE in (host, origin, referer):
        return "duplicate"
    if not host or (origin is None and referer is None):
        return "missing"
    claimed = origin if origin is not None else referer
    return None if _host_of(claimed or "") == host.lower() else "mismatch"


def same_origin(request: Request) -> bool:
    return origin_refusal(request) is None


def from_this_computer(request: Request) -> bool:
    """La page est ouverte sur le poste de l'atelier : adresse `localhost`, sans relais devant.

    Dans Docker, le visiteur a l'adresse de la passerelle, pas `127.0.0.1` : une adresse privée est
    donc acceptée. L'en-tête `Host` se falsifie avec un outil : la vraie barrière reste le port
    lié à `127.0.0.1` par `compose.yaml` (ADR 0051)."""
    if "forwarded" in request.headers or "x-forwarded-for" in request.headers:
        return False
    try:
        name = urlsplit(f"//{_single(request, 'host') or ''}").hostname
        address = ip_address(request.client.host if request.client else "")
    except ValueError:
        return False
    return name in LOCAL_HOSTS and (address.is_loopback or address.is_private)


# Refus anonymes : une ligne par minute et par (type, motif, méthode, famille de chemin).
WINDOW_SECONDS: Final[int] = 60


class RefusalLimiter:
    """Limite les lignes de refus : une par fenêtre et par clé ; la ligne suivante porte
    `suppressed`, le nombre de refus non écrits depuis. En mémoire : remis à zéro au
    redémarrage (aucune ligne perdue n'est inventée)."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self._clock = clock
        self._lock = Lock()
        self._state: dict[tuple[str, ...], tuple[int, int]] = {}

    def admit(self, key: tuple[str, ...]) -> int | None:
        """Nombre de refus supprimés à reporter si la ligne doit être écrite, sinon None."""
        window = int(self._clock().timestamp()) // WINDOW_SECONDS
        with self._lock:
            last, suppressed = self._state.get(key, (-1, 0))
            if last == window:
                self._state[key] = (last, suppressed + 1)
                return None
            self._state[key] = (window, 0)
            return suppressed


def _log_refusal(request: Request, kind: str, extra: dict[str, str] | None = None) -> None:
    """Méthode et chemin seulement : ni paramètres, ni corps, ni en-têtes, ni cookie."""
    payload: dict[str, str | int] = {
        "method": request.method,
        "path": request.url.path,
        **(extra or {}),
    }
    limiter: RefusalLimiter = request.app.state.refusal_limiter
    # Famille de chemin : modèle de la route (`/ordres/{id}`), `*` pour un chemin inconnu.
    family = getattr(request.scope.get("route"), "path", "*")
    key = (kind, str(payload.get("reason", "")), request.method, family)
    suppressed = limiter.admit(key)
    if suppressed is None:
        return
    if suppressed:
        payload["suppressed"] = suppressed
    with request.app.state.session_factory() as db:
        record_event(db, kind=kind, entity="owner", entity_id=0, actor=ANONYMOUS, payload=payload)
        db.commit()


def _route_key(request: Request) -> tuple[str, str]:
    route = request.scope.get("route")
    return request.method, getattr(route, "path", request.url.path)


def is_public(request: Request) -> bool:
    return _route_key(request) in PUBLIC_ROUTES


def _is_automatic(request: Request) -> bool:
    """Rechargement périodique d'un écran ouvert (`hx-trigger="every …"`) : pas une action. Sans
    cette règle, un accueil laissé ouvert garderait la session en vie (ADR 0040)."""
    return request.method == "GET" and "HX-Request" in request.headers


def _return_url(request: Request) -> str:
    """Page à rouvrir après la connexion. Un POST refusé revient à la page du formulaire
    (`Referer` du même hôte) : son adresse n'accepte souvent pas de GET."""
    if request.method == "GET":
        query = request.url.query
        return f"{request.url.path}?{query}" if query else request.url.path
    referer = request.headers.get("referer", "")
    if _host_of(referer) == request.headers.get("host", "").lower():
        parts = urlsplit(referer)
        path = parts.path or "/"
        return f"{path}?{parts.query}" if parts.query else path
    return request.url.path


def require_owner(request: Request) -> None:
    """Dépendance globale « propriétaire exigée »."""
    key = _route_key(request)
    reason = origin_refusal(request) if request.method == "POST" else None
    if reason is not None:
        _log_refusal(request, "post_origin_refused", {"reason": reason})
        raise OriginRefusedError
    if key in ALWAYS_OPEN:
        return
    with request.app.state.session_factory() as db:
        try:
            defined = owner_password_hash(db) is not None
        except PasswordError as exc:
            raise UnreadablePasswordError(exc.key) from None
        if not defined:
            if key in SETUP_ROUTES:
                return
            raise SetupRequiredError
        workshop = key in WORKSHOP_ROUTES
        if key in PUBLIC_ROUTES and not (workshop and request.app.state.hosted):
            return
        token = request.cookies.get(COOKIE_NAME)
        current = find_session(db, token) if token else None
        if current is not None:
            # Un pointage ne prolonge pas la session (ADR 0040).
            if not workshop and not _is_automatic(request) and renew_session(current):
                db.commit()
            return
    _log_refusal(request, "access_denied")
    raise OwnerRequiredError(_return_url(request))
