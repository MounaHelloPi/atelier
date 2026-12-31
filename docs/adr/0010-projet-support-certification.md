# ADR 0010 : Le projet sert aussi de support à la certification Claude Certified Architect

- **Statut :** Accepté (suspension du code remplacée par 0012)
- **Date :** 2026-11-28

## Contexte
Décision du porteur du projet du 2026-11-28 : après la démo Rana, le projet atelier sert aussi à préparer la certification Claude Certified Architect – Foundations. La démo est prévue entre le 2026-12-25 et début janvier 2027.

## Décision
- Le jalon J0 est suspendu jusqu'après la démo Rana : aucun code atelier d'ici là, seulement de la documentation.
- L'intégration avec la boutique ne change pas : le contrat `docs/annexes/openapi-atelier.yaml`, `tools/boutique-mock/`, le jalon J5 et l'ADR 0008 restent tels quels.
- L'architecture ne change pas pour l'examen : ni Agent SDK, ni MCP, ni hooks, ni batch. Les domaines non couverts par le projet sont travaillés dans des exercices séparés, hors de ce dépôt.
- L'ADR 0003 (SDK Anthropic direct) reste en vigueur.
- La clé API reste dans la variable d'environnement `ANTHROPIC_API_KEY`, dans un `.env` local uniquement. Elle n'est jamais lue, affichée ni commitée. Les tests automatisés n'appellent jamais le vrai modèle.
- La correspondance entre les domaines de l'examen et les jalons est tenue dans `docs/certification.md`.

## Alternatives rejetées
- Ajouter au projet les briques de l'examen (Agent SDK, MCP, hooks, batch) : cela contredirait l'ADR 0003 et alourdirait le prototype sans besoin métier.
- Un dépôt séparé pour toute la préparation : on perdrait un cas réel sur lequel s'appuyer.

## Conséquences
- `CLAUDE.md` et `docs/planification.md` indiquent que J0 est suspendu.
- Les lacunes de couverture sont visibles dans `docs/certification.md` et se travaillent hors dépôt.
- Une fois la démo passée, J0 reprend à la tâche 0.2.
