"""Réponses du serveur factice vérifiées contre les schémas de l'annexe 0.3.2."""

import pytest

from .conftest import AUTH, SPEC, conforms

ENTRY = {"quantity": 10, "batch_id": "E-0001", "entered_at": "2026-11-23T10:00:00Z"}
STOCK = "/api/workshop/stock/{sku}/entries"


def post_entry(client, sku="HOOD-MOL-BLEU-48", **over):
    return client.post(STOCK.format(sku=sku), json={**ENTRY, **over}, headers=AUTH)


# ---- l'annexe elle-même
def test_annexe_en_0_3_2_et_deux_echanges():
    assert SPEC["info"]["version"] == "0.3.2"
    assert set(SPEC["paths"]) == {
        "/api/workshop/variants/{sku}",
        "/api/workshop/stock/{sku}/entries",
    }
    assert "webhooks" not in SPEC


# ---- authentification
@pytest.mark.parametrize("path", ["/api/workshop/variants/HOOD-MOL-BLEU-48"])
def test_sans_cle_401(client, path):
    r = client.get(path)
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")
    conforms("Problem", r.json())


def test_entree_sans_cle_401(client):
    r = client.post(STOCK.format(sku="HOOD-MOL-BLEU-48"), json=ENTRY)
    assert r.status_code == 401


# ---- vérifier une référence
@pytest.mark.parametrize(
    ("sku", "status"),
    [
        ("HOOD-MOL-BLEU-48", "PUBLIE"),
        ("PANT-CRE-NOIR-40", "BROUILLON"),
        ("VEST-MOL-NUIT-50", "ARCHIVE"),
    ],
)
def test_reference_connue_quel_que_soit_le_statut(client, sku, status):
    r = client.get(f"/api/workshop/variants/{sku}", headers=AUTH)
    assert r.status_code == 200
    conforms("VariantReference", r.json())
    assert r.json()["sku"] == sku and r.json()["article_status"] == status


def test_reference_inconnue_404(client):
    r = client.get("/api/workshop/variants/NOPE", headers=AUTH)
    assert r.status_code == 404
    conforms("Problem", r.json())


def test_reference_ajoutee_par_le_pilotage(client):
    client.post(
        "/_mock/variants",
        json={"sku": "ROBE-1", "article_name": "Robe", "article_status": "BROUILLON"},
    )
    r = client.get("/api/workshop/variants/ROBE-1", headers=AUTH)
    assert r.status_code == 200
    conforms("VariantReference", r.json())


# ---- entrée de stock
def test_entree_stock_201_rejeu_200_conflit_409(client):
    r = post_entry(client)
    assert r.status_code == 201 and r.json()["applied"] is True
    conforms("StockEntryResult", r.json())
    r2 = post_entry(client)
    assert r2.status_code == 200 and r2.json()["applied"] is False
    conforms("StockEntryResult", r2.json())
    assert client.get("/_mock/stock/HOOD-MOL-BLEU-48").json()["on_hand"] == 10
    r3 = post_entry(client, quantity=9)
    assert r3.status_code == 409
    conforms("Problem", r3.json())


def test_deux_envois_deux_batch_id(client):
    assert post_entry(client).status_code == 201
    assert post_entry(client, batch_id="E-0002").status_code == 201
    assert client.get("/_mock/stock/HOOD-MOL-BLEU-48").json()["on_hand"] == 20


def test_entree_article_archive_acceptee(client):
    assert post_entry(client, sku="VEST-MOL-NUIT-50").status_code == 201


def test_entree_stock_sku_inconnu_404(client):
    assert post_entry(client, sku="NOPE").status_code == 404


def test_entree_stock_quantite_nulle_422(client):
    r = post_entry(client, quantity=0)
    assert r.status_code == 422
    conforms("Problem", r.json())


@pytest.mark.parametrize("batch_id", ["", " ", "   \t"])
def test_batch_id_vide_ou_blanc_422(client, batch_id):
    r = post_entry(client, batch_id=batch_id)
    assert r.status_code == 422
    conforms("Problem", r.json())
    assert r.json()["errors"][0]["field"] == "batch_id"


def test_batch_id_avec_espaces_autour_accepte(client):
    assert post_entry(client, batch_id=" E-1 ").status_code == 201


# ---- débit dépassé (0.3.1)
def test_debit_depasse_429_rien_enregistre_puis_rejeu(client):
    client.post("/_mock/throttle", json={"count": 1, "retry_after": 7})
    r = post_entry(client)
    assert r.status_code == 429
    assert r.headers["Retry-After"] == "7"
    assert r.headers["content-type"].startswith("application/problem+json")
    conforms("Problem", r.json())
    assert client.get("/_mock/stock/HOOD-MOL-BLEU-48").json()["on_hand"] == 0
    r2 = post_entry(client)
    assert r2.status_code == 201 and r2.json()["applied"] is True


def test_debit_depasse_sur_la_verification(client):
    client.post("/_mock/throttle", json={"count": 1})
    r = client.get("/api/workshop/variants/HOOD-MOL-BLEU-48", headers=AUTH)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 0


def test_pilotage_stock_sku_inconnu_404(client):
    """Faute de frappe dans l'adresse du guide (étape 12) : 404 clair, jamais une 500."""
    r = client.get("/_mock/stock/HOOD-MOL-BLEU-46")
    assert r.status_code == 404
    assert r.json()["detail"] == "HOOD-MOL-BLEU-46"
