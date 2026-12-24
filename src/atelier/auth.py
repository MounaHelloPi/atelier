"""Mot de passe et sessions de la propriétaire (tâche 6.2a, ADR 0034 points 3 et 4).

Commandes : `python -m atelier.auth definir-mot-de-passe` (écrit le haché en base, clôt les
sessions) et `python -m atelier.auth hacher` (affiche un haché pour ATELIER_OWNER_PASSWORD_HASH).
Le mot de passe n'est jamais affiché, journalisé ni mis dans un message d'erreur.
"""

import argparse
import base64
import binascii
import getpass
import hashlib
import hmac
import os
import secrets
import sys
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from atelier.config import load_settings
from atelier.db import is_missing_table, make_engine, make_session_factory
from atelier.events import record_event
from atelier.i18n import translate
from atelier.models import OwnerCredential, OwnerSession, utcnow

HASH_ENV = "ATELIER_OWNER_PASSWORD_HASH"
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
# Le défaut d'OpenSSL (32 Mo) refuse n=2**15, r=8 : il faut 128 * n * r octets et un peu plus.
SCRYPT_MAXMEM = 64 * 1024 * 1024
SALT_BYTES = 16
# Un seul compte, donc une seule ligne : deux créations au même instant se heurtent sur ce numéro.
OWNER_ID = 1
KEY_BYTES = 64
MIN_LENGTH = 10
PREFIX = "scrypt"
# Bornes d'un haché accepté : au-delà, il est traité comme mal formé (coût ou taille aberrants).
N_MIN, N_MAX = 2**4, 2**20
RP_MAX = 16
SALT_MIN, SALT_MAX = 8, 64
KEY_MIN, KEY_MAX = 16, 128


class PasswordError(ValueError):
    """Refus lié au mot de passe ; `key` est la clé du catalogue, sans le mot de passe."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=SCRYPT_MAXMEM, dklen=length
    )


def hash_password(
    password: str, *, n: int | None = None, r: int = SCRYPT_R, p: int = SCRYPT_P
) -> str:
    """Haché `scrypt:n:r:p:sel:cle`, sel et clé en base64 url-safe sans remplissage (sans `$`)."""
    n = n or SCRYPT_N
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, salt, n, r, p, KEY_BYTES)
    return f"{PREFIX}:{n}:{r}:{p}:{_b64(salt)}:{_b64(key)}"


def _parse(value: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = value.split(":")
    if len(parts) != 6 or parts[0] != PREFIX:
        return None
    try:
        n, r, p = (int(x) for x in parts[1:4])
        salt, key = _unb64(parts[4]), _unb64(parts[5])
    except (ValueError, binascii.Error):
        return None
    if not N_MIN <= n <= N_MAX or n & (n - 1):
        return None
    if not (1 <= r <= RP_MAX and 1 <= p <= RP_MAX):
        return None
    if not (SALT_MIN <= len(salt) <= SALT_MAX and KEY_MIN <= len(key) <= KEY_MAX):
        return None
    return n, r, p, salt, key


def is_valid_hash(value: str) -> bool:
    return _parse(value) is not None


def verify_password(password: str, stored: str) -> bool:
    """Comparaison à temps constant, avec les paramètres stockés dans le haché."""
    parsed = _parse(stored)
    if parsed is None:
        return False
    n, r, p, salt, key = parsed
    try:
        candidate = _derive(password, salt, n, r, p, len(key))
    except (ValueError, MemoryError):
        return False
    return hmac.compare_digest(candidate, key)


def check_new_password(password: str, confirmation: str) -> None:
    if len(password) < MIN_LENGTH:
        raise PasswordError("auth.error.too_short")
    if not hmac.compare_digest(password.encode("utf-8"), confirmation.encode("utf-8")):
        raise PasswordError("auth.error.mismatch")


def token_digest(token: str) -> str:
    """Empreinte SHA-256 du jeton de session : seule elle va en base."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def owner_password_hash(session: Session) -> str | None:
    """Haché en vigueur : la variable d'environnement si elle est remplie, sinon la base."""
    from_env = (os.environ.get(HASH_ENV) or "").strip()
    if from_env:
        if not is_valid_hash(from_env):
            raise PasswordError("auth.error.invalid_env_hash")
        return from_env
    row = session.scalars(select(OwnerCredential).order_by(OwnerCredential.id.desc())).first()
    return row.password_hash if row else None


def set_owner_password(session: Session, password_hash: str) -> None:
    """Remplace le haché en base et clôt toutes les sessions ouvertes.

    Tracé `owner_password_set`, sans le haché (ADR 0034 point 6)."""
    now = utcnow()
    existing = session.scalars(select(OwnerCredential)).all()
    for row in existing[1:]:
        session.delete(row)
    if existing:
        existing[0].password_hash = password_hash
        existing[0].set_at = now
    else:
        session.add(OwnerCredential(id=OWNER_ID, password_hash=password_hash, set_at=now))
    session.execute(
        update(OwnerSession).where(OwnerSession.closed_at.is_(None)).values(closed_at=now)
    )
    session.flush()
    record_event(session, kind="owner_password_set", entity="owner", entity_id=0, actor="owner")
    session.flush()


def create_owner_password(session: Session, password_hash: str) -> bool:
    """Premier mot de passe, depuis l'écran (ADR 0051). Faux si un mot de passe existe déjà, même
    créé au même instant par un autre envoi : il n'est jamais remplacé."""
    if owner_password_hash(session) is not None:
        return False
    session.add(OwnerCredential(id=OWNER_ID, password_hash=password_hash, set_at=utcnow()))
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return False
    record_event(session, kind="owner_password_set", entity="owner", entity_id=0, actor="owner")
    return True


# Fin de session (ADR 0040) : sans action pendant IDLE_MINUTES, et au plus tard SESSION_HOURS
# après la connexion, même avec des actions.
SESSION_HOURS = 8
IDLE_MINUTES = 15
# Une prolongation par minute au plus : pas une écriture en base à chaque page.
RENEW_AFTER = timedelta(minutes=1)


def open_session(session: Session) -> str:
    """Nouvelle session, close après IDLE_MINUTES sans action ; renvoie le jeton, seule
    l'empreinte va en base."""
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session.add(
        OwnerSession(
            token_hash=token_digest(token),
            created_at=now,
            expires_at=now + timedelta(minutes=IDLE_MINUTES),
        )
    )
    session.flush()
    return token


def find_session(session: Session, token: str) -> OwnerSession | None:
    """Session ouverte et non expirée de ce jeton, sinon None."""
    row = session.scalars(
        select(OwnerSession).where(OwnerSession.token_hash == token_digest(token))
    ).first()
    if row is None or row.closed_at is not None or row.expires_at <= utcnow():
        return None
    return row


def renew_session(row: OwnerSession) -> bool:
    """Repousse la fin après une action ; vrai si la ligne a changé (à valider par l'appelant)."""
    limit = row.created_at + timedelta(hours=SESSION_HOURS)
    target = min(utcnow() + timedelta(minutes=IDLE_MINUTES), limit)
    if target - row.expires_at < RENEW_AFTER:
        return False
    row.expires_at = target
    return True


def close_session(session: Session, token: str) -> None:
    session.execute(
        update(OwnerSession)
        .where(OwnerSession.token_hash == token_digest(token), OwnerSession.closed_at.is_(None))
        .values(closed_at=utcnow())
    )
    session.flush()


def _ask(locale: str) -> str:
    password = getpass.getpass(translate(locale, "auth.prompt.password"))
    confirmation = getpass.getpass(translate(locale, "auth.prompt.confirm"))
    check_new_password(password, confirmation)
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m atelier.auth")
    parser.add_argument("command", choices=["definir-mot-de-passe", "hacher"])
    args = parser.parse_args(argv)
    settings = load_settings()
    locale = settings.locale
    try:
        password = _ask(locale)
    except PasswordError as exc:
        print(translate(locale, exc.key, min=MIN_LENGTH), file=sys.stderr)
        return 1
    value = hash_password(password)
    del password
    if args.command == "hacher":
        print(value)
        return 0
    engine = make_engine(settings.database_url)
    try:
        with make_session_factory(engine)() as session:
            set_owner_password(session, value)
            session.commit()
    except SQLAlchemyError as exc:
        # Ni trace, ni requête, ni paramètres : le haché y figurerait.
        key = "auth.error.db_generic"
        if is_missing_table(exc):
            key = "auth.error.db_not_migrated"
        print(translate(locale, key), file=sys.stderr)
        return 1
    finally:
        del value
        engine.dispose()
    print(translate(locale, "auth.password_set"))
    # L'adresse dit quelle base a changé : hors Docker, ce n'est pas celle de l'atelier de Docker.
    url = engine.url
    print(translate(locale, "auth.password_set_where", database=url.render_as_string()))
    if url.get_backend_name() == "sqlite":
        print(translate(locale, "auth.password_set_outside_docker"))
    if (os.environ.get(HASH_ENV) or "").strip():
        print(translate(locale, "auth.env_overrides"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
