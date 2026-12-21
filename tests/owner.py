"""Session de test de la propriétaire (tâche 6.2b) : écrans de la propriétaire seulement.

Le pointage et le grand écran restent testés sans connexion (`define_owner_password` seul).
Haché à coût réduit (n=16) : la connexion des tests reste rapide ; la vraie connexion par
`POST /connexion` est testée à part (`tests/test_login.py`).
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from atelier.auth import hash_password, open_session, set_owner_password
from atelier.guards import COOKIE_NAME

TEST_PASSWORD = "mot-de-passe-de-test"
TEST_HASH = hash_password(TEST_PASSWORD, n=16)


def define_owner_password(app: FastAPI) -> None:
    """Mot de passe défini, sans session : sinon tout répond 503 (ADR 0034 point 3)."""
    with app.state.session_factory() as db:
        set_owner_password(db, TEST_HASH)
        db.commit()


def login_owner(client: TestClient) -> TestClient:
    """Définit le mot de passe, ouvre une session en base et pose son cookie sur le client."""
    app = client.app
    assert isinstance(app, FastAPI)
    define_owner_password(app)
    with app.state.session_factory() as db:
        token = open_session(db)
        db.commit()
    client.cookies.set(COOKIE_NAME, token)
    return client
