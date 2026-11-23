# Serveur factice de la boutique

Construit à partir de `docs/annexes/openapi-atelier.yaml` du dépôt parent (contrat 0.2.1). État en mémoire, pour développer l'atelier sans la vraie boutique.

## Lancer
    pip install -r requirements.txt
    uvicorn mock_boutique.app:app --port 8081
    pytest

Clé API de test : `dev-key` (variable `WORKSHOP_API_KEY`). Documentation interactive : http://localhost:8081/docs

## Routes du contrat
GET /api/workshop/reference-lists (ETag, 304) · POST /api/workshop/articles (Idempotency-Key) · POST /api/workshop/stock/{sku}/entries · GET /api/workshop/orders?since=&cursor=&limit=

## Pilotage du scénario (hors contrat)
- POST /_mock/reset : vide l'état.
- POST /_mock/orders {"lines":[{"sku":"…","quantity":1}]} : crée une commande. Si `WEBHOOK_URL` est défini, envoie `order.created` signé (HMAC-SHA256 de `<X-Timestamp>.<corps>`, en-têtes X-Key-Id, X-Timestamp, X-Signature ; secret `WEBHOOK_SECRET`, identifiant `WEBHOOK_KEY_ID`).
- PATCH /_mock/orders/{id}/status?status=paid : change le statut (la commande réapparaît dans GET /orders).
- POST /_mock/reference/{liste}/{code}/active?is_active=false : désactive un code, la version des listes change.

## Limites
Pas de réessais de webhook, pas de rotation de secret, pas de persistance. Les tests vérifient les réponses contre les schémas de l'annexe.
