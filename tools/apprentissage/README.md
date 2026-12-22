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
- L'agent reçoit les règles actives, le rapport et des exemples où les ouvrières sont OUV01, OUV02…, renumérotées à chaque exemple. Il propose une liste de critères que le planificateur connaît et un cas d'eval, ou rien ; le code écrit le texte des règles (ADR 0041).
- Le code vérifie la proposition avec le planificateur, sans appel : critères connus, nouveau cas raté avant et réussi après, anciens cas toujours réussis, plus de corrections de la semaine retrouvées. Refusée : seuls `rapport.md` et `trace.json` sont écrits dans `docs/apprentissage/<semaine>/`. Acceptée : en plus `regles.txt`, `cas.yaml` et `proposition.md`.
- Ensuite : ouvrir une PR avec ce dossier, lancer l'eval indiquée dans `proposition.md` (`--regles` et `--cas-en-plus`), verdict « accepté » exigé.
- `--reponse fichier.json` : rejoue une réponse enregistrée (une `trace.json`, ou une réponse simulée), sans appel.

## Adoption (ADR 0037)

```
python -m tools.apprentissage adopter docs/apprentissage/2026-W51 --eval docs/eval/2026-W51-regle.json
```

- Copie `regles.txt` dans `src/atelier/planning/regles.txt` et `cas.yaml` dans `tools/eval/cas/`, dans la PR.
- Refusée, sans rien modifier, si l'eval n'est pas « acceptée », vient d'un autre modèle (eval simulée comprise), porte d'autres règles, une ancienne empreinte des consignes, ou ne contient pas tous les cas.
- La règle entre en service à la fusion : l'atelier en fait la version suivante à la première utilisation, tracée au journal.
- `adopter` repasse aussi tous les cas de plan au planificateur.

## Démonstration (ADR 0041)

```
python -m tools.apprentissage demonstration
```

- Joue la semaine de démo en mémoire (une dizaine de secondes, aucun appel, base de l'atelier non touchée) et écrit dans `docs/apprentissage/demo-simulee/`.
- Réel : les plans, le rapport des écarts, les vérifications, l'effet calculé. **Simulé :** les corrections de la propriétaire et la réponse de l'agent (`reponse-demo.json`). Cela montre la boucle, pas la qualité de l'agent.
