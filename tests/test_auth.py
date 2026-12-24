"""Tâche 6.2a : haché du mot de passe, commandes, sessions en base (ADR 0034 points 3 et 4)."""

import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from atelier import auth
from atelier.db import create_all, make_engine, make_session_factory
from atelier.models import OwnerCredential, OwnerSession, utcnow
from tests.database import database_url

PASSWORD = "Mot-de-passe-de-test-42"


@pytest.fixture
def session():
    engine = make_engine(database_url())
    create_all(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


def test_two_hashes_of_same_password_differ_and_both_verify() -> None:
    first, second = auth.hash_password(PASSWORD), auth.hash_password(PASSWORD)
    assert first != second
    assert auth.verify_password(PASSWORD, first)
    assert auth.verify_password(PASSWORD, second)


def test_hash_format_and_parameters() -> None:
    value = auth.hash_password(PASSWORD)
    assert "$" not in value and " " not in value
    parts = value.split(":")
    assert len(parts) == 6
    assert parts[:4] == ["scrypt", str(2**15), "8", "1"]
    assert "=" not in parts[4] + parts[5]
    assert PASSWORD not in value


def test_verify_uses_stored_parameters() -> None:
    cheap = auth.hash_password(PASSWORD, n=2**4, r=1, p=1)
    assert cheap.startswith("scrypt:16:1:1:")
    assert auth.verify_password(PASSWORD, cheap)
    assert not auth.verify_password(PASSWORD + "x", cheap)


def test_wrong_password_refused() -> None:
    assert not auth.verify_password("autre-mot-de-passe", auth.hash_password(PASSWORD))


@pytest.mark.parametrize(
    "bad", ["", "abc", "bcrypt:1:2:3:a:b", "scrypt:x:8:1:a:b", "scrypt:16:8:1:!!:b", "scrypt$"]
)
def test_malformed_hash_never_verifies(bad: str) -> None:
    assert not auth.verify_password(PASSWORD, bad)
    assert not auth.is_valid_hash(bad)


def _with(value: str, index: int, new: str) -> str:
    parts = value.split(":")
    parts[index] = new
    return ":".join(parts)


@pytest.mark.parametrize(
    ("index", "new"),
    [
        (1, str(2**3)),
        (1, str(2**21)),
        (1, "24"),
        (2, "0"),
        (2, "17"),
        (3, "0"),
        (3, "17"),
        (4, auth._b64(b"x" * 7)),
        (4, auth._b64(b"x" * 65)),
        (5, auth._b64(b"x" * 15)),
        (5, auth._b64(b"x" * 129)),
    ],
)
def test_hash_out_of_bounds_is_malformed(index: int, new: str) -> None:
    value = _with(auth.hash_password(PASSWORD, n=2**4, r=1, p=1), index, new)
    assert not auth.is_valid_hash(value)
    assert not auth.verify_password(PASSWORD, value)


def test_short_and_mismatched_passwords_refused() -> None:
    with pytest.raises(auth.PasswordError) as short:
        auth.check_new_password("123456789", "123456789")
    assert short.value.key == "auth.error.too_short"
    with pytest.raises(auth.PasswordError) as diff:
        auth.check_new_password(PASSWORD, PASSWORD + "x")
    assert diff.value.key == "auth.error.mismatch"
    auth.check_new_password("0123456789", "0123456789")


def test_password_never_in_error_message() -> None:
    with pytest.raises(auth.PasswordError) as exc:
        auth.check_new_password(PASSWORD, PASSWORD + "x")
    assert PASSWORD not in str(exc.value) and PASSWORD not in repr(exc.value)


def test_env_hash_has_priority(session, monkeypatch) -> None:
    auth.set_owner_password(session, auth.hash_password("base-mot-de-passe"))
    env_hash = auth.hash_password(PASSWORD, n=2**4, r=1, p=1)
    monkeypatch.setenv("ATELIER_OWNER_PASSWORD_HASH", env_hash)
    assert auth.owner_password_hash(session) == env_hash
    monkeypatch.setenv("ATELIER_OWNER_PASSWORD_HASH", "")
    assert auth.verify_password("base-mot-de-passe", auth.owner_password_hash(session) or "")


def test_invalid_env_hash_refused(session, monkeypatch) -> None:
    monkeypatch.setenv("ATELIER_OWNER_PASSWORD_HASH", PASSWORD)
    with pytest.raises(auth.PasswordError) as exc:
        auth.owner_password_hash(session)
    assert PASSWORD not in str(exc.value)


def test_no_password_defined(session, monkeypatch) -> None:
    monkeypatch.delenv("ATELIER_OWNER_PASSWORD_HASH", raising=False)
    assert auth.owner_password_hash(session) is None


def test_redefining_password_closes_sessions(session) -> None:
    auth.set_owner_password(session, auth.hash_password(PASSWORD, n=2**4, r=1, p=1))
    now = utcnow()
    session.add(
        OwnerSession(token_hash="a" * 64, created_at=now, expires_at=now + timedelta(hours=12))
    )
    session.flush()
    auth.set_owner_password(session, auth.hash_password("nouveau-mot-de-passe", n=2**4, r=1, p=1))
    assert session.scalars(select(OwnerSession.closed_at)).one() is not None
    assert len(session.scalars(select(OwnerCredential)).all()) == 1


def test_token_digest_is_sha256_hex() -> None:
    digest = auth.token_digest("jeton")
    assert len(digest) == 64 and "jeton" not in digest


def test_command_definir_mot_de_passe(tmp_path: Path, monkeypatch, capsys) -> None:
    url = database_url(tmp_path / "a.db")
    engine = make_engine(url)
    create_all(engine)
    engine.dispose()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    answers = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr(auth.getpass, "getpass", lambda prompt="": next(answers))
    assert auth.main(["definir-mot-de-passe"]) == 0
    out = capsys.readouterr()
    assert PASSWORD not in out.out + out.err
    # Elle dit quelle base a changé, sans son mot de passe, et prévient si ce n'est pas Docker.
    assert engine.url.render_as_string() in out.out
    outside_docker = engine.url.get_backend_name() == "sqlite"
    assert ("docker compose exec atelier" in out.out) == outside_docker
    engine = make_engine(url)
    with make_session_factory(engine)() as s:
        monkeypatch.delenv("ATELIER_OWNER_PASSWORD_HASH", raising=False)
        assert auth.verify_password(PASSWORD, auth.owner_password_hash(s) or "")
    engine.dispose()


def _unmigrated_or_failing(tmp_path: Path, monkeypatch, *, migrated: bool) -> str:
    url = database_url(tmp_path / "b.db")
    if migrated:
        engine = make_engine(url)
        create_all(engine)
        engine.dispose()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    answers = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr(auth.getpass, "getpass", lambda prompt="": next(answers))
    return url


def test_command_on_unmigrated_database(tmp_path: Path, monkeypatch, capsys) -> None:
    _unmigrated_or_failing(tmp_path, monkeypatch, migrated=False)
    assert auth.main(["definir-mot-de-passe"]) == 1
    out = capsys.readouterr()
    assert "alembic upgrade head" in out.err
    assert "Traceback" not in out.err and "scrypt:" not in out.out + out.err
    assert PASSWORD not in out.out + out.err


def test_command_on_write_error(tmp_path: Path, monkeypatch, capsys) -> None:
    from sqlalchemy.exc import OperationalError

    _unmigrated_or_failing(tmp_path, monkeypatch, migrated=True)
    seen: list[str] = []

    def boom(session, value: str) -> None:
        seen.append(value)
        raise OperationalError("UPDATE owner_credential SET password_hash=?", (value,), None)

    monkeypatch.setattr(auth, "set_owner_password", boom)
    assert auth.main(["definir-mot-de-passe"]) == 1
    out = capsys.readouterr()
    text = out.out + out.err
    assert seen and seen[0] not in text and "scrypt:" not in text
    assert "UPDATE" not in text and "Traceback" not in text and PASSWORD not in text
    assert "alembic" not in text and out.err.strip()


def test_command_refuses_mismatch(tmp_path: Path, monkeypatch, capsys) -> None:
    url = database_url(tmp_path / "a.db")
    engine = make_engine(url)
    create_all(engine)
    engine.dispose()
    monkeypatch.setenv("DATABASE_URL", url)
    answers = iter([PASSWORD, PASSWORD + "x"])
    monkeypatch.setattr(auth.getpass, "getpass", lambda prompt="": next(answers))
    assert auth.main(["definir-mot-de-passe"]) == 1
    out = capsys.readouterr()
    assert PASSWORD not in out.out + out.err
    assert "différent" in out.err


def test_command_hacher_prints_hash_only(monkeypatch, capsys) -> None:
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    answers = iter([PASSWORD, PASSWORD])
    monkeypatch.setattr(auth.getpass, "getpass", lambda prompt="": next(answers))
    assert auth.main(["hacher"]) == 0
    printed = capsys.readouterr().out.strip()
    assert printed.startswith("scrypt:") and PASSWORD not in printed
    assert auth.verify_password(PASSWORD, printed)


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker absent")
def test_hash_read_from_env_file_by_compose_is_intact(tmp_path: Path) -> None:
    value = auth.hash_password(PASSWORD, n=2**4, r=1, p=1)
    (tmp_path / ".env").write_text(f"ATELIER_OWNER_PASSWORD_HASH={value}\n", encoding="utf-8")
    (tmp_path / "compose.yaml").write_text(
        "services:\n  app:\n    image: busybox\n    environment:\n"
        "      ATELIER_OWNER_PASSWORD_HASH: ${ATELIER_OWNER_PASSWORD_HASH}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 and "compose" in result.stderr and "unknown" in result.stderr:
        pytest.skip("docker compose absent")
    assert result.returncode == 0, "docker compose config a échoué (sortie non recopiée)"
    import json

    env = json.loads(result.stdout)["services"]["app"]["environment"]
    assert env["ATELIER_OWNER_PASSWORD_HASH"] == value
