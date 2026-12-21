# Rapport des écarts entre plan proposé et plan validé (ADR 0035)

```
python -m tools.apprentissage --semaine 2026-W51 --sortie docs/apprentissage/2026-W51.md
```

- Lit la base de l'atelier (`DATABASE_URL`, comme le serveur). N'appelle jamais le modèle.
- Sans `--semaine` : la semaine en cours. Sans `--sortie` : le rapport s'affiche à l'écran.
- Pour chaque décision de l'agent de la semaine : validé tel quel, validé après changements, refusé, devenu invalide, sans suite, refusé par le vérificateur (avec ses violations), panne.
- Pour chaque changement d'affectation de la propriétaire : type (autre ouvrière, autre place dans la file, carte placée), opération, motif s'il a été donné.
- Aucun code ni prénom d'ouvrière, aucun total par personne : le rapport décrit des cartes et des opérations.
- Les règles ne changent jamais à partir de ce rapport sans PR ni eval.

## Proposition de règle par l'agent (ADR 0036)

```
python -m tools.apprentissage proposer --semaine 2026-W51 --a-blanc   # ce qui serait envoyé, aucun appel
python -m tools.apprentissage proposer --semaine 2026-W51             # un appel au modèle
```

- Aucun appel sous 3 changements dans la semaine (`--min-ecarts`).
- L'agent reçoit les règles actives, le rapport et des exemples où les ouvrières sont C01, C02…, renumérotées à chaque exemple. Il propose les règles complètes et un cas d'eval, ou rien.
- Le code vérifie la proposition. Refusée : seuls `rapport.md` et `trace.json` sont écrits dans `docs/apprentissage/<semaine>/`. Acceptée : en plus `regles.txt`, `cas.yaml` et `proposition.md`.
- Ensuite : ouvrir une PR avec ce dossier, lancer l'eval indiquée dans `proposition.md` (`--regles` et `--cas-en-plus`), verdict « accepté » exigé. Si la porteuse du projet valide, la même PR change les règles et déplace le cas dans `tools/eval/cas/`.
