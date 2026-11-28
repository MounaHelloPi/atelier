# CLAUDE.md : atelier de confection (système multi-agent)

Système qui pilote un atelier de confection de 12 personnes au maximum, de la réception des bobines aux pièces contrôlées, repassées, cachetées et entrées en stock, puis qui se synchronise avec la boutique e-commerce.

## Sources de vérité (à lire avant toute tâche)
- `SPEC.md` : périmètre, rôles, agents, règles terrain, jalons et critères de fin.
- `docs/adr/` : décisions d'architecture. Une décision acceptée ne se contredit pas sans nouvel ADR.
- `docs/planification.md` : tâches du jalon en cours, avec critères d'acceptation.
- `docs/annexes/openapi-atelier.yaml` : contrat avec la boutique (référence, ne pas modifier).
- `docs/glossaire.md` : vocabulaire. Le respecter dans le code, les routes et les écrans.

## État
Phase 0a : prototype avec données fictives. Jalon en cours : **J0 Socle**, suspendu jusqu'après la démo Rana (prévue entre le 2026-12-25 et début janvier 2027) : documentation seulement, aucun code atelier (ADR 0010, proposé). Mettre à jour cette ligne à chaque changement de jalon.

## Règles de travail
1. Un seul jalon à la fois. Ne coder que les tâches du jalon en cours. Une idée hors jalon va dans `docs/planification.md` (section « Idées »), pas dans le code.
2. Avant de coder une tâche : lire ses critères d'acceptation, proposer un plan court (fichiers touchés, tests prévus), attendre ma validation. Écrire les tests d'abord.
3. Toute décision d'architecture ou de dépendance nouvelle passe par un ADR (`/nouvel-adr`), statut « Proposé » jusqu'à ma validation.
4. Définition de terminé : critères d'acceptation vérifiés, `pytest` et `ruff check` verts, docs et planification à jour, aucun secret dans le dépôt.
5. Si une consigne est ambiguë ou contredit un ADR : poser la question, ne pas deviner.

## Invariants des agents IA (non négociables)
- L'agent propose, l'humain décide. Les décisions critiques (lancement de production, heures supplémentaires, rebut, publication, décisions RH) sont validées par le gérant.
- Un agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités, avec des entrées et des sorties validées par Pydantic.
- Un agent ne reçoit que des identifiants anonymes d'ouvrières, jamais de nom.
- Interdits aux agents : payer, commander, publier, modifier la paie, sanctionner, licencier.
- Les calculs (planification, totaux, heures) se font en code, pas par le modèle.
- Toute règle, seuil, standard ou consigne d'agent modifié est testé sur des cas passés avant d'être validé.

## Données et secrets
- Phase 0a : uniquement des données fictives (`Faker`, graine fixe). Aucune donnée personnelle réelle.
- Secrets (clé API Anthropic, clé et secrets de la boutique) en variables d'environnement, jamais dans le code ni dans git. Modèle : `.env.example`.

## Langue et conventions
- Documentation, interface et messages utilisateur en français. Identifiants du code (modules, classes, fonctions, routes) en anglais.
- Python 3.12, typage complet, `ruff` pour le format et le lint, `pytest` pour les tests.
- Git : une branche par tâche (`feat/j0-1-…`, `docs/…`), un worktree si une autre branche a des modifications en cours, commits courts au format `type(portée): message` (`feat`, `fix`, `docs`, `test`, `refactor`, `chore`). Pas de `git push` sans que je le demande.

## Commandes
- `pip install -e ".[dev]"` : installation.
- `pytest` : tests. `ruff check . && ruff format --check .` : qualité.
- `uvicorn atelier.main:app --reload` : serveur (à partir du J0).
- Serveur factice de la boutique : voir `tools/boutique-mock/README.md`.

## Commandes de session
`/jalon` (état du jalon), `/tache` (démarrer une tâche), `/nouvel-adr`, `/revue` (revue avant commit, via le sous-agent `reviewer`).
