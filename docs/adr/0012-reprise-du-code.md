# ADR 0012 : Reprise du code avant la démo et mode de travail par étape

- **Statut :** Accepté
- **Date :** 2026-11-30
- **Remplace :** la suspension du code de l'ADR 0010 (le reste de l'ADR 0010 reste en vigueur)

## Contexte
L'ADR 0010 suspendait tout code atelier jusqu'après la démo. La démo est désormais fixée au 15 janvier 2027 et le projet présenté est l'atelier : il faut le construire avant.

## Décision
- Le code reprend tout de suite. Les jalons J0 à J6 sont remplacés par cinq étapes de construction (voir `SPEC.md` §9 et `docs/planification.md`).
- Repère : le 20 décembre 2026, le parcours simple (étape 1) fonctionne sur le poste de la propriétaire, essayé par elle. Sinon, on réduit d'abord les fonctionnalités.
- Mode de travail : un plan par étape, validé par la porteuse du projet ; ensuite les tâches de l'étape s'enchaînent sans nouvelle validation, tests d'abord, une branche et une pull request par tâche.
- Les branches sont poussées et les pull requests ouvertes par la session ; jamais de push direct sur `master` ; seule la porteuse du projet fusionne. Un ADR « Proposé » est accepté quand sa pull request est fusionnée.
- La session lit les tickets ouverts au démarrage et entre deux tâches, et termine par un rapport court (fait, écarts, questions).
- Le volet certification de l'ADR 0010 reste valable ; `docs/certification.md` suit les nouvelles décisions.

## Alternatives rejetées
- Garder la suspension : rien à montrer à la démo.
- Valider chaque tâche une par une : trop lent pour le repère du 20 décembre.

## Conséquences
`CLAUDE.md` et `.claude/commands/` sont mis à jour (plus de validation par tâche, push des branches autorisé).
