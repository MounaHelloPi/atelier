from datetime import UTC, datetime, timedelta

from mock_boutique.app import sign

from .conftest import AUTH, conforms

KEY = "k" * 20


def draft(**over):
    body = {
        "external_id": "MOD-1",
        "name": "Hoodie oversize",
        "article_type": "TOP",
        "material": "MOLLETON",
        "price_minor": 89000,
        "variants": [{"sku": "HOOD-48", "size": 48, "color": "BLEU-POUSSIEREUX"}],
    }
    body.update(over)
    return body


def create(client, key=KEY, **over):
    return client.post(
        "/api/workshop/articles", json=draft(**over), headers={**AUTH, "Idempotency-Key": key}
    )


# ---- authentification
def test_sans_cle_401(client):
    r = client.get("/api/workshop/reference-lists")
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")


# ---- listes de référence
def test_reference_lists_etag_et_304(client):
    r = client.get("/api/workshop/reference-lists", headers=AUTH)
    assert r.status_code == 200
    conforms("ReferenceLists", r.json())
    assert r.headers["ETag"] == r.json()["version"]
    r2 = client.get(
        "/api/workshop/reference-lists", headers={**AUTH, "If-None-Match": r.json()["version"]}
    )
    assert r2.status_code == 304 and r2.content == b""


def test_reference_lists_version_change(client):
    v1 = client.get("/api/workshop/reference-lists", headers=AUTH).json()["version"]
    client.post("/_mock/reference/colors/BLEU-NUIT/active", params={"is_active": False})
    r = client.get("/api/workshop/reference-lists", headers={**AUTH, "If-None-Match": v1})
    assert r.status_code == 200 and r.json()["version"] != v1
    assert "BLEU-NUIT" not in [c["code"] for c in r.json()["colors"]]


# ---- articles
def test_creation_brouillon_201_puis_rejeu_200(client):
    r = create(client)
    assert r.status_code == 201
    conforms("ArticleCreated", r.json())
    assert r.json()["status"] == "BROUILLON"
    r2 = create(client)
    assert r2.status_code == 200 and r2.json() == r.json()


def test_meme_cle_autre_corps_422(client):
    create(client)
    r = create(client, name="Autre nom")
    assert r.status_code == 422


def test_external_id_existant_autre_cle_409(client):
    create(client)
    r = create(client, key="z" * 20, variants=[{"sku": "AUTRE", "size": 48, "color": "NOIR"}])
    assert r.status_code == 409


def test_code_inactif_422_avec_detail(client):
    client.post("/_mock/reference/colors/BLEU-NUIT/active", params={"is_active": False})
    r = create(client, variants=[{"sku": "X-1", "size": 48, "color": "BLEU-NUIT"}])
    assert r.status_code == 422
    conforms("Problem", r.json())
    err = r.json()["errors"][0]
    assert err["field"] == "variants[0].color" and err["rejected_value"] == "BLEU-NUIT"


def test_prix_a_virgule_refuse(client):
    r = create(client, price_minor=89.5)
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "price_minor"


def test_champ_manquant_sans_rejected_value(client):
    body = draft()
    del body["name"]
    r = client.post("/api/workshop/articles", json=body, headers={**AUTH, "Idempotency-Key": KEY})
    err = r.json()["errors"][0]
    assert r.status_code == 422 and err["field"] == "name" and "rejected_value" not in err


def test_sku_deja_utilise_422(client):
    create(client)
    r = create(client, key="y" * 20, external_id="MOD-2")
    assert r.status_code == 422 and r.json()["errors"][0]["message"] == "SKU déjà utilisé"


def test_cle_idempotence_trop_courte_422(client):
    r = create(client, key="court")
    assert r.status_code == 422


# ---- stock
def test_entree_stock_201_rejeu_200_conflit_409(client):
    create(client)
    entry = {"quantity": 10, "batch_id": "L0001", "entered_at": "2026-11-23T10:00:00Z"}
    r = client.post("/api/workshop/stock/HOOD-48/entries", json=entry, headers=AUTH)
    assert r.status_code == 201 and r.json()["applied"] is True
    conforms("StockEntryResult", r.json())
    r2 = client.post("/api/workshop/stock/HOOD-48/entries", json=entry, headers=AUTH)
    assert r2.status_code == 200 and r2.json()["applied"] is False
    r3 = client.post(
        "/api/workshop/stock/HOOD-48/entries", json={**entry, "quantity": 9}, headers=AUTH
    )
    assert r3.status_code == 409


def test_entree_stock_sku_inconnu_404(client):
    entry = {"quantity": 1, "batch_id": "L1", "entered_at": "2026-11-23T10:00:00Z"}
    assert (
        client.post("/api/workshop/stock/NOPE/entries", json=entry, headers=AUTH).status_code == 404
    )


def test_entree_stock_quantite_nulle_422(client):
    create(client)
    entry = {"quantity": 0, "batch_id": "L1", "entered_at": "2026-11-23T10:00:00Z"}
    assert (
        client.post("/api/workshop/stock/HOOD-48/entries", json=entry, headers=AUTH).status_code
        == 422
    )


# ---- commandes
def test_commandes_pagination_et_curseur(client):
    for _ in range(3):
        client.post("/_mock/orders", json={"lines": [{"sku": "HOOD-48", "quantity": 1}]})
    since = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    p1 = client.get(
        "/api/workshop/orders", params={"since": since, "limit": 2}, headers=AUTH
    ).json()
    conforms("OrderPage", p1)
    assert len(p1["orders"]) == 2 and p1["next_cursor"]
    p2 = client.get(
        "/api/workshop/orders",
        params={"since": since, "limit": 2, "cursor": p1["next_cursor"]},
        headers=AUTH,
    ).json()
    assert len(p2["orders"]) == 1 and p2["next_cursor"] is None
    ids = [o["order_id"] for o in p1["orders"] + p2["orders"]]
    assert len(set(ids)) == 3


def test_commande_statut_modifie_reapparait(client):
    o = client.post("/_mock/orders", json={"lines": [{"sku": "HOOD-48", "quantity": 1}]}).json()[
        "order"
    ]
    client.patch(f"/_mock/orders/{o['order_id']}/status", params={"status": "paid"})
    since = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    got = client.get("/api/workshop/orders", params={"since": since}, headers=AUTH).json()["orders"]
    assert got[0]["status"] == "paid"


def test_since_invalide_422(client):
    r = client.get("/api/workshop/orders", params={"since": "pas-une-date"}, headers=AUTH)
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "since"


def test_curseur_invalide_422(client):
    r = client.get(
        "/api/workshop/orders",
        params={"since": "2026-01-01T00:00:00Z", "cursor": "zzz"},
        headers=AUTH,
    )
    assert r.status_code == 422


# ---- signature du webhook
def test_signature_webhook_deterministe():
    assert sign("s", "1700000000", b"{}") == sign("s", "1700000000", b"{}")
    assert sign("s", "1700000000", b"{}") != sign("s", "1700000001", b"{}")
    assert sign("s", "1700000000", b"{}").startswith("sha256=")
