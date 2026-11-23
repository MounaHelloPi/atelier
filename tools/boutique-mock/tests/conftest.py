import pathlib

import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from mock_boutique.app import API_KEY, app

_HERE = pathlib.Path(__file__).resolve()
_CANDIDATES = [
    _HERE.parents[1] / "docs/annexes/openapi-atelier.yaml",
    _HERE.parents[3] / "docs/annexes/openapi-atelier.yaml",
]
SPEC = yaml.safe_load(next(c for c in _CANDIDATES if c.exists()).read_text(encoding="utf-8"))
AUTH = {"Authorization": f"Bearer {API_KEY}"}


@pytest.fixture()
def client():
    c = TestClient(app)
    c.post("/_mock/reset")
    return c


def conforms(schema_name: str, instance) -> None:
    """Vérifie une réponse contre un schéma de l'annexe OpenAPI."""
    schema = {"$ref": f"#/components/schemas/{schema_name}", "components": SPEC["components"]}
    Draft202012Validator(schema).validate(instance)
