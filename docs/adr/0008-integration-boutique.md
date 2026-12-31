# ADR 0008 : Intégration boutique par le contrat 0.2.1 et un serveur factice

- **Statut :** Remplacé par 0018
- **Date :** 2026-11-23

## Contexte
La boutique (back-office et vitrine) est développée à part, code d'abord. Elle exporte l'OpenAPI et reste seule à décrémenter le stock.

## Décision
`docs/annexes/openapi-atelier.yaml` (0.2.1) est la référence. Entrées de stock par lot, idempotentes. Articles toujours créés en brouillon, publication humaine. Montants en millimes. Codes de listes de référence, jamais de valeur en dur. Erreurs en RFC 7807. Webhook `order.created` signé (HMAC sur « horodatage.corps », X-Key-Id, rotation à deux secrets). Lecture périodique des commandes en rattrapage. Développement contre `tools/boutique-mock/`.

## Alternatives rejetées
Stock en valeur absolue : efface les ventes. Filtrage par IP : adresse de sortie non fixe.

## Conséquences
Le contrat ne se modifie pas côté atelier : toute demande de changement est proposée à la boutique. Tests de conformité des réponses contre l'annexe.
