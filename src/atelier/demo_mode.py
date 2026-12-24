"""Mode démo choisi à l'écran « Paramètres » (tâche 8.12, ADR 0044).

L'atelier réel et la démo sont deux applications complètes dans le même serveur, chacune avec sa
base et son heure. Une requête va à l'une ou à l'autre selon le mode, gardé dans la base réelle.
Changer de mode n'efface rien. La connexion reste celle de l'atelier réel, à l'heure réelle.
`python -m atelier.demo_mode`, avant le serveur, l'ouvre déjà en mode démo (ADR 0046).
"""

import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import Lock

from fastapi import FastAPI
from sqlalchemy import inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Receive, Scope, Send

from atelier.clock import from_local, running_at
from atelier.config import DEMO_START, load_settings
from atelier.db import make_engine, make_session_factory
from atelier.events import record_event
from atelier.i18n import translate
from atelier.models import Setting

KEY = "demo_mode"
PACKAGE = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)


class DemoModeError(RuntimeError):
    """Changement impossible, rien n'a changé ; `key` est la clé du message."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def demo_path(database_url: str) -> Path | None:
    """Base de la démo, à côté de la vraie : `atelier.db` donne `atelier-demo.db`. None pour une
    base en mémoire ou d'un autre type : le mode démo ne se choisit pas à l'écran."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return None
    path = Path(url.database)
    return path.with_name(f"{path.stem}-demo{path.suffix}")


def _run(path: Path, start: datetime, *command: str) -> None:
    """Dans un autre processus : remplir la semaine change l'heure de tout le programme, et un
    vrai pointage peut arriver pendant ce temps. Ni clé du modèle ni boutique."""
    env = os.environ | {
        "DATABASE_URL": f"sqlite:///{path.as_posix()}",
        "ATELIER_DEMO_NOW": start.isoformat(timespec="minutes"),
        "ATELIER_AUTH": "active",
        "ATELIER_SHOP_URL": "",
        "ANTHROPIC_API_KEY": "",
        "PYTHONPATH": str(PACKAGE.parent),
    }
    done = subprocess.run(
        [sys.executable, "-m", *command], env=env, capture_output=True, text=True, check=False
    )
    if done.returncode:
        logger.error("demo database failed: %s", done.stderr or done.stdout)
        raise DemoModeError("settings.error.failed")


def migrate(path: Path, start: datetime) -> None:
    """Crée la base, ou la met au niveau du programme après une mise à jour."""
    ini = next(p for p in (Path("alembic.ini"), PACKAGE.parents[1] / "alembic.ini") if p.exists())
    _run(path, start, "alembic", "-c", str(ini.resolve()), "upgrade", "head")


def fill(path: Path, start: datetime) -> None:
    _run(path, start, "atelier.demo", "--si-vide")


class DemoMode:
    """`start` : heure de l'atelier au début de la démo. `build` : crée l'application de démo sur
    sa base et donne son horloge ; appelé à chaque activation, l'heure repart donc de `start` ou
    du dernier pointage."""

    def __init__(
        self,
        path: Path,
        start: datetime,
        real_sessions: Callable[[], Session],
        build: Callable[[str], tuple[FastAPI, Callable[[], datetime]]],
    ) -> None:
        self._path, self._start = path, start
        self._real_sessions, self._build = real_sessions, build
        self._lock = Lock()
        self._running: tuple[FastAPI, Callable[[], datetime]] | None = None
        self._known = False

    def current(self) -> tuple[FastAPI, Callable[[], datetime]] | None:
        """Application de démo et son horloge si ce mode est choisi. Lu en base au premier appel :
        le mode survit à un redémarrage."""
        if not self._known:
            with self._lock:
                if not self._known:
                    self._resume()
        return self._running

    def _resume(self) -> None:
        with self._real_sessions() as db:
            if not inspect(db.get_bind()).has_table(Setting.__tablename__):
                return  # migrations pas encore passées : on relira
            chosen = db.get(Setting, KEY)
        if chosen is not None and chosen.value == "on" and self._path.exists():
            try:
                migrate(self._path, self._start)
                self._open()
            except DemoModeError:  # l'atelier réel s'ouvre, l'erreur est au journal du serveur
                logger.error("demo mode left off")
        self._known = True

    def turn_on(self) -> None:
        with self._change("on"):
            if self._path.exists():
                migrate(self._path, self._start)
            else:
                self._create()
            self._open()

    def turn_off(self) -> None:
        with self._change("off"):
            self._close()

    def reset(self) -> None:
        """Une semaine neuve remplace la base de démo, jamais la vraie."""
        with self._change("on", kind="demo_mode.reset"):
            self._create()
            self._open()

    @contextmanager
    def _change(self, value: str, *, kind: str | None = None) -> Iterator[None]:
        """Un seul changement à la fois ; le mode n'est écrit que s'il a réussi."""
        self.current()
        if not self._lock.acquire(blocking=False):
            raise DemoModeError("settings.error.busy")
        try:
            yield
            with running_at(None), self._real_sessions() as db:
                db.merge(Setting(key=KEY, value=value))
                kind = kind or f"demo_mode.{value}"
                record_event(db, kind=kind, entity="setting", entity_id=0, actor="owner")
                db.commit()
        finally:
            self._lock.release()

    def _create(self) -> None:
        """La base neuve est préparée à part, puis prend la place de l'ancienne."""
        new = self._path.with_name(f"{self._path.name}.new")
        new.unlink(missing_ok=True)
        try:
            migrate(new, self._start)
            fill(new, self._start)
            self._close()
            new.replace(self._path)
        except OSError as exc:  # sous Windows, un fichier encore ouvert ne se remplace pas
            if self._path.exists():
                self._open()
            raise DemoModeError("settings.error.busy") from exc
        finally:
            new.unlink(missing_ok=True)

    def _open(self) -> None:
        self._close()
        self._running = self._build(f"sqlite:///{self._path.as_posix()}")

    def _close(self) -> None:
        if self._running is not None:
            self._running[0].state.engine.dispose()
        self._running = None


class DemoSwitch:
    """Première étape de chaque requête : l'atelier réel, ou la démo avec son heure."""

    def __init__(self, app: ASGIApp, demo: DemoMode) -> None:
        self._app, self._demo = app, demo

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        running = self._demo.current() if scope["type"] == "http" else None
        if running is None:
            await self._app(scope, receive, send)
            return
        app, now = running
        with running_at(now):
            await app(scope, receive, send)


def main() -> int:
    """Le mode est noté dans la base réelle : le serveur, lancé ensuite, s'ouvre sur la démo."""
    settings = load_settings()
    path = demo_path(settings.database_url) if settings.demo_now is None else None
    if path is None:
        print(translate(settings.locale, "settings.demo.fixed"), file=sys.stderr)
        return 1
    engine = make_engine(settings.database_url)
    try:
        # Aucun serveur ici : l'application de démo n'a pas de page à servir.
        def no_pages(url: str) -> tuple[FastAPI, Callable[[], datetime]]:
            app = FastAPI()
            app.state.engine = make_engine(url)
            return app, lambda: from_local(DEMO_START)

        DemoMode(path, DEMO_START, make_session_factory(engine), no_pages).turn_on()
    except DemoModeError as err:
        print(translate(settings.locale, err.key), file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
