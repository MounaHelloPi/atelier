# ADR 0024 : Périmètre de la démo : pas d'évaluation individuelle, règles fixes, boutique suspendue

- **Statut :** Proposé
- **Date :** 2026-12-11
- **Complète :** ADR 0013, ADR 0016 (partiellement remplacés pour la démo), mentions dans ADR 0022 et 0023

## Contexte
La démo est le 15 janvier 2027. Le plan de l'étape 4 prévoyait une évaluation individuelle des ouvrières à J30 (ponctualité, défauts, seuils, rendement), un écran d'édition des règles avec bouton « Tester », des classes de défauts, et un mode démo d'un mois de données. La propriétaire a décidé de réduire ce périmètre le 11 décembre 2026 : l'ambiance de l'atelier doit être douce et efficace, et la démo doit tenir dans le temps restant.

## Décision
- **Pas d'évaluation individuelle.** Aucune note, aucun classement, aucune évaluation à 30 jours, ni rendement, ni seuil, ni horaire ou tolérance. L'écran montre les **blocages et leur cause** (absence, machine, matière, consigne…). « Machine » est une simple cause, sans table des machines.
- **Temps :** même temps estimé pour toutes les ouvrières, puis médiane après 5 lots d'une opération (ADR 0016 et `ATELIER_MEDIAN_MIN_BATCHES` inchangés).
- **Défauts :** un seul type de défaut, puis « retouche » ou « rebut ». Ni classe (critique, majeur, mineur) ni seuil pour la démo.
- **Règles fixes pour la démo.** L'écran d'édition des règles et le bouton « Tester » sont hors démo. Toute modification future d'une règle passe l'eval avant activation (ADR 0013, invariant de `CLAUDE.md`).
- **Eval réduite** à un script d'une dizaine de cas, hors CI.
- **Mode démo** : une semaine de données fictives (au lieu d'un mois), graine fixe.
- **Hors démo** (après la démo) : pause sur consigne (tâche 5.1) et première pièce bloquante (tâche 5.2). Elles ne sont pas supprimées.
- **Boutique suspendue jusqu'à la démo, pas arrêtée.** Ce qui est fusionné (tâches 1.2 et 1.8) est gardé. Aucun nouveau travail sur la boutique avant la démo. La démo doit tourner sans elle, avec l'adaptateur en mémoire (`FakeShop`).
- **SQLite jusqu'à la démo.** PostgreSQL reste la cible après la démo (ADR 0002, inchangé).

## Ce qui ne change pas
- ADR 0013 : l'agent construit le plan, le code le vérifie, la propriétaire le valide.
- Les calculs (durées, médianes, blocages) restent en code, pas par le modèle.
- Le journal reste en ajout seul (ADR 0016, ADR 0023).

## Statut des ADR touchés
- ADR 0013 et ADR 0016 sont **Accepté** : leur corps n'est pas modifié (le README interdit de modifier un ADR accepté). Seule la ligne de statut indique « partiellement remplacé par 0024 ».
- ADR 0022 et 0023 sont **Proposé** : leur mention de l'évaluation est reformulée.

## Alternatives rejetées
- **Évaluation réduite** (note sans seuil, ou classement) : contraire à l'ambiance voulue par la propriétaire.
- **Règles modifiables à l'écran sans « Tester »** : viole l'eval avant activation (ADR 0013, `CLAUDE.md`).
- **Table des machines** pour les blocages : hors périmètre de la démo.
- **Garder les horaires et la tolérance sans évaluation** : ils ne servaient qu'à l'évaluation.
- **Arrêter la boutique** : la démo doit tourner sans elle, mais le travail déjà fusionné reste utile.

## Conséquences
- Le libellé « Journée à compléter (exclue de l'évaluation) » (`src/atelier/locales/fr.json`) et deux commentaires de code (`src/atelier/planning/incidents.py`, `src/atelier/models.py`) parlent d'une évaluation qui n'existe plus. Ils seront changés dans une tâche de code ; cette PR de documentation ne touche pas au code (suivi dans `docs/A-FAIRE.md`).
- La marque « journée à compléter » reste une donnée sans effet en démo.
- Affichage des blocages au grand écran : non tranché, décidé par Claude pour l'instant (propriétaire seulement), à confirmer (`docs/A-FAIRE.md`).
- Aucune tâche de l'étape 4 ne doit reprendre une évaluation, un seuil ou une classe sans nouvel ADR.
