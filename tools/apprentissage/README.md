# Rapport des écarts entre plan proposé et plan validé (ADR 0035)

```
python -m tools.apprentissage --semaine 2026-W51 --sortie docs/apprentissage/2026-W51.md
```

- Lit la base de l'atelier (`DATABASE_URL`, comme le serveur). N'appelle jamais le modèle.
- Sans `--semaine` : la semaine en cours. Sans `--sortie` : le rapport s'affiche à l'écran.
- Pour chaque décision de l'agent de la semaine : validé tel quel, validé après changements, refusé, devenu invalide, sans suite, refusé par le vérificateur (avec ses violations), panne.
- Pour chaque changement d'affectation de la propriétaire : type (autre ouvrière, autre place dans la file, carte placée), opération, motif s'il a été donné.
- Aucun code ni prénom d'ouvrière, aucun total par personne : le rapport décrit des cartes et des opérations.
- Les règles ne changent jamais à partir de ce rapport sans PR ni eval (étape A.2 à venir).
