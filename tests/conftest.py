from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from atelier.clock import simulate
from atelier.db import create_all, make_engine, make_session_factory
from atelier.models import (
    Article,
    Card,
    CardKind,
    Operation,
    OrderLine,
    ProductionOrder,
    Variant,
)
from tests.database import SERVER, check_server, database_url, drop_databases, existing_databases


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", help="Une part des tests, par exemple 1/3 (ADR 0059).")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Un test sur N, dans l'ordre : les tests longs d'un même fichier se répartissent."""
    if part := config.getoption("--part"):
        number, total = (int(n) for n in part.split("/"))
        if not 1 <= number <= total:
            raise pytest.UsageError(f"--part={part} : attendu 1/N à N/N")
        items[:] = items[number - 1 :: total]


def pytest_sessionstart() -> None:
    try:
        check_server()
    except OperationalError:
        pytest.exit(
            "Les tests demandent PostgreSQL : `docker compose up -d postgres`, "
            "ou un autre serveur dans ATELIER_TEST_DATABASE_URL.",
            returncode=1,
        )


@pytest.fixture(autouse=True)
def no_real_model_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Variable vide : l'atelier ne cherche pas la clé du compte Windows (ADR 0033). Les tests
    n'appellent jamais le vrai modèle."""
    for name in ("ANTHROPIC", "ATELIER_GEMINI", "ATELIER_OPENROUTER", "ATELIER_NVIDIA"):
        monkeypatch.setenv(f"{name}_API_KEY", "")


@pytest.fixture(autouse=True)
def never_the_workshop_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sans adresse, le code ouvre la base de l'atelier de ce poste : jamais pendant un test."""
    monkeypatch.setenv("DATABASE_URL", SERVER)


@pytest.fixture(autouse=True)
def real_clock_after_each_test() -> Iterator[None]:
    """L'horloge simulée vaut pour tout le processus : sans ce retour à l'heure réelle, le test
    suivant garderait la date du précédent."""
    yield
    simulate(None)


@pytest.fixture(autouse=True)
def same_origin_test_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chaque client de tests envoie un `Origin` de son propre hôte (ADR 0034 point 5), comme
    un navigateur sur une page de l'atelier. Le contrôle d'origine reste actif dans
    l'application : un test le contourne seulement en retirant ou changeant l'en-tête."""
    original = TestClient.__init__

    def init(self: TestClient, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        if "origin" not in self.headers:
            self.headers["Origin"] = f"{self.base_url.scheme}://{self.base_url.netloc.decode()}"

    monkeypatch.setattr(TestClient, "__init__", init)


@pytest.fixture(autouse=True, scope="module")
def no_module_database_left() -> Iterator[None]:
    yield
    drop_databases()


@pytest.fixture(autouse=True)
def no_database_left(no_module_database_left: None) -> Iterator[None]:
    """Sauf celles que des tests du même fichier partagent, créées avant ce test."""
    shared = existing_databases()
    yield
    drop_databases(keep=shared)


@pytest.fixture
def session() -> Iterator[Session]:
    engine = make_engine(database_url())
    create_all(engine)
    with make_session_factory(engine)() as s:
        yield s
    engine.dispose()


@pytest.fixture
def order(session: Session) -> ProductionOrder:
    article = Article(name="Pantalon test")
    variant = Variant(article=article, sku="PANT-TEST-M")
    o = ProductionOrder(article=article, due_date=date(2027, 1, 10))
    o.lines.append(OrderLine(variant=variant, quantity=20))
    session.add(o)
    session.flush()
    return o


@pytest.fixture
def card(session: Session, order: ProductionOrder) -> Card:
    op = Operation(code="ASM", name="Assemblage")
    c = Card(order=order, kind=CardKind.BATCH, operation=op, quantity=10)
    session.add(c)
    session.flush()
    return c
