# Serveur factice de la boutique

Construit à partir de `docs/annexes/openapi-atelier.yaml` du dépôt parent (contrat 0.3.2). État en mémoire, pour développer l'atelier sans la vraie boutique.

## Lancer
    pip install -r requirements.txt
    uvicorn mock_boutique.app:app --port 8081

Tests : `pip install -r requirements-dev.txt`, puis `pytest`.

Clé API de test : `dev-key` (variable `WORKSHOP_API_KEY`). Documentation interactive : http://localhost:8081/docs

## Routes du contrat (deux échanges, ADR 0018)
- `GET /api/workshop/variants/{sku}` : vérifier une référence (200 quel que soit le statut de l'article, 404 si inconnue).
- `POST /api/workshop/stock/{sku}/entries` : entrée de stock idempotente par (`sku`, `batch_id`) ; 201, rejeu 200, autres valeurs 409, `batch_id` vide ou blanc 422.
- Les deux : 401 sans clé, 429 avec `Retry-After` quand le débit est dépassé (rien n'est enregistré).

Références fictives au démarrage : `HOOD-MOL-BLEU-48` (publié), `PANT-CRE-NOIR-40` (brouillon), `VEST-MOL-NUIT-50` (archivé), et `PANT-LARGE-{BLANC,NOIR,BLEU}-{46 à 54}` (publié), pour la démo.

## Pilotage du scénario (hors contrat)
- POST /_mock/reset : remet l'état de départ.
- POST /_mock/variants {"sku": "…", "article_name": "…", "article_status": "BROUILLON|PUBLIE|ARCHIVE"} : ajoute une référence.
- GET /_mock/stock/{sku} : stock reçu pour ce SKU.
- POST /_mock/throttle {"count": n, "retry_after": s} : les n prochains appels du contrat répondent 429.

## Limites
Pas de persistance, débit simulé (pas de vraie fenêtre de temps). Les tests vérifient les réponses contre les schémas de l'annexe.
