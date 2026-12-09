# ADR 0019 : Départ avec un lot en cours, le lot passe en pause

- **Statut :** Accepté
- **Date :** 2026-12-05
- **Complète :** ADR 0015, ADR 0016

## Contexte
La tâche 1.4 refusait le départ d'une ouvrière tant qu'un lot était en cours. Une ouvrière qui a fini ses heures ne peut pas être retenue dans l'atelier parce que son lot demande encore du temps (décision de la porteuse du projet, 5 décembre 2026).

## Décision
- Le départ est toujours accepté. Si un lot est en cours, il passe « en pause » au départ ; le pointage de départ porte la carte.
- La durée d'un lot est la somme des intervalles travaillés : d'un début de lot à sa fin, ou au départ qui l'a mis en pause. La nuit n'est jamais comptée.
- Le lot en pause reste à l'ouvrière ; elle le reprend en pointant « début de lot » sur la même carte.
- Reprise par une autre ouvrière (absence le lendemain) : étape 2, tâche 2.1. D'ici là, elle est refusée au pointage.
- L'état « en pause » de l'ADR 0016 sert donc aussi au départ, en plus de la pause d'une opération (étape 5).

## Alternatives rejetées
- Refuser le départ : retient l'ouvrière dans l'atelier.
- Terminer le lot au départ : le lot n'est pas fini, la quantité et la durée seraient fausses.

## Conséquences
Le plan doit garder un lot en pause à son ouvrière quand elle est présente (vérificateur, tâche 1.6). Un lot oublié la veille ne bloque plus l'ouvrière ; seul l'oubli du départ reste à corriger (idée « correction de pointage »).
