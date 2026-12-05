---
description: Démarrer une tâche de l'étape en cours (argument = numéro, ex. 1.2)
argument-hint: <numéro de tâche>
---
Tâche demandée : $ARGUMENTS

1. Lis les tickets ouverts (`gh issue list`). Lis la tâche dans `docs/planification.md`, les ADR concernés et `CLAUDE.md`. Refuse si la tâche n'est pas dans l'étape en cours.
2. Si le plan de l'étape n'a pas encore été validé, propose-le et attends la validation. S'il l'a été, enchaîne sans redemander ; pose seulement les questions bloquantes.
3. Crée la branche (ou le worktree), écris les tests d'abord, implémente, lance `pytest` et `ruff`.
4. Mets à jour `docs/planification.md`, commite, pousse la branche et ouvre la PR (jamais sur `master` directement). Dans la PR : critères d'acceptation vérifiés un à un, points ouverts.
