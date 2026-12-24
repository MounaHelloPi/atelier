# ADR 0047 : Personne n'attend tant qu'un travail est prêt

- **Statut :** Accepté
- **Date :** 2026-12-24
- **Précise :** ADR 0038 (sens des règles 1 et 2 pour le code)

## Contexte
Le planificateur prenait les cartes dans l'ordre strict des priorités et donnait chacune à la moins occupée. Une ouvrière libre recevait donc une étape urgente qui attendait encore l'étape précédente, et sa file commençait par une attente. Dans la journée rejouée le 24 décembre 2026, `C05` ne fait rien de 11 h 05 à 16 h, alors qu'un lot urgent prêt à assembler attend chez une autre. La comparaison avec l'ancienne démarche (un essai réel) donne 10 cartes finies contre 13.

## Décision
- Le code place d'abord la carte qui peut **commencer le plus tôt** ; à égalité, la plus prioritaire (urgence, échéance, puis coupe avant lots, comme avant).
- Elle va à celle qui peut la commencer le plus tôt ; à égalité, à la moins occupée.
- « Commande urgente d'abord » veut dire : une carte urgente **prête** passe devant toute carte ordinaire. Une étape urgente qui attend la précédente laisse passer un travail prêt.
- Le même principe vaut pour l'ordre choisi par la propriétaire (ADR 0042).
- Inchangé : `regles.txt`, le vérificateur, les cartes en cours et en pause, l'alerte de délai. La règle « même ouvrière » reste disponible et non activée (ADR 0041).
- La semaine passée de la démo garde l'ancienne règle, figée dans `atelier.demo_plan` : son matin et les numéros de `docs/demo.md` ne changent pas.

## Alternatives rejetées
- **Garder l'ordre strict et laisser l'ouvrière sauter une carte pas prête :** essayé sur trois tirages, 12 à 13 cartes finies ; les urgences n'avancent pas plus vite.
- **À égalité, préférer celle qui vient de finir l'étape d'avant :** un peu plus rapide à l'essai (16 à 17 cartes), mais cela active en douce la règle « même ouvrière », que la porteuse du projet a choisi de ne pas activer.
- **Solveur d'optimisation :** déjà écarté par l'ADR 0038.

## Conséquences
- Même journée rejouée sans modèle, trois tirages des durées : 15 cartes finies au lieu de 10 à 12, dont 4 ou 5 de la commande urgente au lieu de 2 à 4.
- Une étape urgente peut attendre la fin d'un lot ordinaire commencé juste avant qu'elle soit prête : un lot en cours ne bouge jamais.
- La copie JavaScript de la simulation en ligne suit la même règle (test de comparaison).
