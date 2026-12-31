# ADR 0006 : Machine à états par lot et journal d'événements en ajout seul

- **Statut :** Remplacé par 0016
- **Date :** 2026-11-23

## Contexte
Il faut suivre chaque lot de la réception à l'entrée en stock, avec une trace datée pour la qualité et le suivi RH.

## Décision
Machine à états par lot, transitions explicites et testées. Journal d'événements en ajout seul : jamais de modification ni de suppression.

## Alternatives rejetées
États modifiables sans historique : pas de trace.

## Conséquences
Les corrections sont de nouveaux événements, signalés. Les rapports se calculent depuis le journal.
