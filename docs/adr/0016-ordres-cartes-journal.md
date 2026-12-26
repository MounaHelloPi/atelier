# ADR 0016 : États d'ordre et de carte de travail, journal en ajout seul

- **Statut :** Accepté ; partiellement remplacé par 0024 (rapports d'évaluation retirés de la démo) ; copie figée au lancement : remplacé par 0067
- **Date :** 2026-11-30
- **Remplace :** ADR 0006

## Contexte
L'ADR 0006 suivait chaque lot sur une chaîne de 15 étapes. Réception, repos, rétraction, matelas et contrôle des pièces coupées ne sont plus suivis : la coupe devient une carte du plan.

## Décision
- **Ordre de fabrication** : brouillon → lancé → en coupe → en production → partiellement livré → terminé. « Partiellement livré » sert à partir de l'étape 4 (retouches).
- **Carte de travail** (coupe, lot sur une opération, retouche) : à faire → en cours → terminée ; « en pause » si l'opération est mise en pause (étape 5).
- Transitions explicites, refusées si interdites, testées ; chaque transition écrit un événement.
- Journal d'événements en ajout seul : jamais de modification ni de suppression. Les corrections (pointage, consigne) sont de nouveaux événements, avec auteur et motif.
- SQLAlchemy 2 et Alembic (ADR 0002 inchangé).

## Alternatives rejetées
Garder les 15 étapes : suivi d'étapes non utilisées, saisie inutile.

## Conséquences
Les rapports (durées réelles, évaluation) se calculent depuis le journal.
