# ADR 0059 : Tests en parallèle sur GitHub, courts quand le code ne change pas

- **Statut :** Accepté
- **Date :** 2026-12-25
- **Complète :** ADR 0011 (intégration continue)

## Contexte
Chaque pull request lançait les 1 400 tests l'un après l'autre : environ 11 minutes, même pour un guide ou un réglage d'hébergement. La porteuse du projet a demandé le 25 décembre 2026 de ne plus attendre pour rien.

## Décision
- `tools/ci_tests.py` lit les fichiers changés par la pull request :
  - documentation ou hébergement seulement : les tests qui lisent ces fichiers, et rien d'autre ;
  - tout autre fichier, même inconnu : tous les tests.
- Tous les tests se partagent entre trois machines (`pytest --part=1/3`), et sur chacune entre ses processeurs (`pytest-xdist`, nouvelle dépendance de développement). Chaque test a déjà sa propre base (ADR 0054), donc rien n'est partagé.
- Sur `master`, tous les tests passent toujours.
- Le contrôle « Qualité et tests » garde son nom et résume les autres. Il est toujours rendu, réussi ou en échec, jamais en attente.
- Le PostgreSQL jetable de la CI n'attend pas le disque (`fsync` coupé). Celui de l'atelier n'est pas concerné.

## Alternatives écartées
- `paths-ignore` de GitHub : le contrôle n'apparaît pas du tout, et les tests du guide et de l'hébergement ne passent plus.
- Choisir les tests d'après le code modifié : un oubli laisserait passer une erreur.
- `pytest-split` : une dépendance de plus pour un partage que quelques lignes font.

## Conséquences
- Un nouveau fichier de documentation ou d'hébergement hors des dossiers connus lance tout, tant qu'il n'est pas ajouté à la liste.
- Un test qui lit un de ces fichiers doit être ajouté à `SHORT_TESTS`.
