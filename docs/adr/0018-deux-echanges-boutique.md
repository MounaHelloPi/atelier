# ADR 0018 : Deux échanges avec la boutique derrière une interface

- **Statut :** Accepté ; partiellement remplacé par 0064 (article inconnu accepté)
- **Date :** 2026-11-30
- **Remplace :** ADR 0008

## Contexte
L'ADR 0008 prévoyait listes de référence, création d'article, lecture des commandes et webhook. L'atelier n'a besoin que de deux échanges, et le connecteur boutique doit rester facultatif.

## Décision
- Deux échanges seulement :
  1. **Vérifier une référence** à la saisie d'un ordre : tout SKU existant est accepté, quel que soit le statut de l'article ; un SKU inconnu est refusé.
  2. **Entrée de stock**, idempotente : un identifiant (`batch_id`) propre à chaque envoi, réutilisé tel quel en cas de rejeu ; un ordre peut avoir plusieurs envois. La boutique reste seule à décrémenter le stock. Forme du contrat : une entrée par SKU, idempotente par (`sku`, `batch_id`), avec la date d'entrée ; l'atelier fige à la création de l'envoi son `batch_id`, sa date et ses lignes, et un envoi reste « en attente » tant que toutes ses lignes ne sont pas passées (un rejeu n'envoie que les lignes manquantes).
- Les deux échanges passent par une interface Python ; le reste de l'atelier ne dépend que d'elle. Un adaptateur factice sert au développement et aux tests ; l'adaptateur HTTP suit le contrat.
- Le contrat unique vit dans le dépôt de la boutique. `docs/annexes/openapi-atelier.yaml` en est une copie, mise à jour quand un ticket l'annonce, avec le serveur factice et un test de contrat.
- Plus de création d'article, de lecture des commandes ni de webhook.

## Alternatives rejetées
Garder le contrat 0.2.1 complet : beaucoup de code sans usage pour l'atelier.

## Conséquences
L'atelier se développe sans attendre la boutique. Un mode sans boutique est possible plus tard (après la démo) grâce à l'interface.
