---
description: Démarrer une tâche du jalon en cours (argument = numéro, ex. 0.2)
argument-hint: <numéro de tâche>
---
Tâche demandée : $ARGUMENTS

1. Lis la tâche dans `docs/planification.md`, les ADR concernés et `CLAUDE.md`. Refuse si la tâche n'est pas dans le jalon en cours.
2. Propose un plan court : fichiers touchés, tests à écrire d'abord, ADR éventuel. Pose tes questions bloquantes. **Arrête-toi et attends ma validation.**
3. Après validation : crée la branche (ou le worktree), écris les tests d'abord, implémente, lance `pytest` et `ruff`.
4. Termine par : critères d'acceptation vérifiés un à un, fichiers modifiés, points ouverts. Mets à jour `docs/planification.md`. Commit sans push.
