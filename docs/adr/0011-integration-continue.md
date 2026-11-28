# ADR 0011 : Intégration continue avec GitHub Actions

- **Statut :** Proposé
- **Date :** 2026-11-28

## Contexte
Le dépôt est public sur GitHub. La définition de terminé exige `pytest` et `ruff` verts et aucun secret dans le dépôt, mais rien ne le vérifie aujourd'hui en dehors du poste local.

## Décision
- Un workflow GitHub Actions (`.github/workflows/ci.yml`), déclenché sur chaque pull request et sur chaque push vers `master` et `feat/**`.
- Tâche « Qualité et tests » : Ubuntu, Python 3.12, `pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .`, `pytest`.
- Tâche « Recherche de secrets » : gitleaks (`gitleaks/gitleaks-action`) sur tout l'historique.
- Droits minimaux (`contents: read`), annulation des exécutions dépassées, délai maximal par tâche.
- Aucun secret GitHub configuré, en particulier pas de `ANTHROPIC_API_KEY`, fixée à vide en CI : les tests n'appellent jamais le vrai modèle.

## Alternatives rejetées
- Pas de CI : la définition de terminé reste vérifiée à la main seulement.
- Hooks Git locaux (pre-commit) : exclus pour l'instant (ADR 0010) et contournables.
- Autre service de CI : inutile, le dépôt est déjà sur GitHub.

## Conséquences
- Une nouvelle dépendance tierce : `gitleaks/gitleaks-action`.
- Extensions prévues plus tard, avec leurs jalons : migrations Alembic sur SQLite vide (J0 0.2), tests de conformité contre `tools/boutique-mock` et l'annexe OpenAPI (J5).
- Pas de déploiement depuis la CI tant que l'hébergeur n'est pas choisi (ADR 0007).
