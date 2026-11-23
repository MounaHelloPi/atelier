import pathlib

import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from mock_boutique.app import API_KEY, app

SPEC = yaml.safe_load((pathlib.Path(__file__).parent.parent / "docs/annexes/openapi-atelier.yaml").read_text(encoding="utf-8"))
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
