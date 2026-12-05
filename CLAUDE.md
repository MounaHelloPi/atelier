# CLAUDE.md : agent de pilotage d'un atelier de confection

Système qui pilote un atelier de confection de 12 personnes au maximum, de l'ordre de fabrication à l'entrée en stock dans la boutique : un seul agent construit le plan, le code le vérifie, la propriétaire le valide.

## Sources de vérité (à lire avant toute tâche)
- `SPEC.md` : périmètre, rôles, parcours, ordre de construction.
- `docs/adr/` : décisions d'architecture. Une décision acceptée ne se contredit pas sans nouvel ADR.
- `docs/planification.md` : tâches de l'étape en cours, avec critères d'acceptation.
- `docs/annexes/openapi-atelier.yaml` : copie du contrat de la boutique (mise à jour seulement quand un ticket l'annonce).
- `docs/glossaire.md` : vocabulaire. Le respecter dans le code, les routes et les écrans.

## État
Données fictives. Étape en cours : **1, parcours simple**. Repère : parcours simple essayé par la propriétaire le 20 décembre 2026. Démo le 15 janvier 2027. Mettre à jour cette ligne à chaque changement d'étape.

## Règles de travail
1. Une seule étape à la fois. Une idée hors étape va dans `docs/planification.md` (section « Idées »), pas dans le code.
2. Pour chaque étape : proposer un plan (fichiers, tests, ADR) et attendre la validation. Ensuite, enchaîner les tâches de l'étape sans redemander, tests d'abord.
3. Une branche et une pull request par tâche. Pousser les branches et ouvrir les PR ; jamais de push direct sur `master` ; seule la porteuse du projet fusionne.
4. Toute décision d'architecture ou de dépendance nouvelle passe par un ADR (`/nouvel-adr`), « Proposé » jusqu'à la fusion de sa PR.
5. Lire les tickets ouverts au démarrage et entre deux tâches. Finir chaque session par le rapport décrit plus bas.
6. Définition de terminé : critères d'acceptation vérifiés, `pytest` et `ruff check` verts, docs et planification à jour, aucun secret dans le dépôt.
7. Si une consigne est ambiguë ou contredit un ADR : poser la question, ne pas deviner.

## Décider seul ou demander
**Décider seul**, et noter le choix dans la PR :
- tout choix technique réversible qui respecte la SPEC et les ADR (noms, structure, tests, découpage des tâches d'une étape validée, documentation) ;
- une dépendance nouvelle, avec son ADR dans la PR.

**Demander avant d'agir**, seulement si :
- une règle métier est absente, ambiguë ou à changer ;
- le contrat entre projets est concerné ;
- la sécurité, les secrets ou les données personnelles sont en jeu ;
- l'action est irréversible (suppression de données, réécriture d'historique) ;
- il faut une dépense ou une action manuelle de la porteuse du projet ;
- une fonctionnalité serait retirée ou reportée ;
- il s'agit du plan d'une nouvelle étape.

**Pour demander :** regrouper les questions, donner une recommandation pour chacune, continuer le travail qui n'en dépend pas.

**PR :** ne jamais attendre une fusion. Si la tâche suivante dépend d'une PR ouverte, partir de sa branche et indiquer l'ordre de fusion.

**Accès bloqué :** ne pas contourner ; le signaler dans le rapport.

**Rapport de fin de session :** fait / choix pris seul / PR à fusionner dans l'ordre / écarts / questions.

## Rôles
Propriétaire (saisit, valide, contrôle, règle) et ouvrières (pointent par code). Aucun nom en dur.

## Invariants de l'agent (non négociables)
- Un seul agent. Il propose, la propriétaire décide : chaque plan et chaque mise à jour sont validés par elle.
- L'agent construit le plan à partir des règles en français ; le code vérifie le plan (absentes, compétences, ordre des opérations, lots oubliés ou en double, lot en cours non déplacé) ; un plan refusé n'est jamais affiché.
- L'agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités, entrées et sorties validées par Pydantic.
- L'agent ne reçoit que des codes d'ouvrières, jamais de nom.
- Interdits à l'agent : payer, commander, publier, modifier des heures ou une évaluation, sanctionner, licencier.
- Les calculs (totaux, durées, médianes, évaluation) se font en code, pas par le modèle.
- Toute règle ou consigne modifiée passe l'eval avant activation. Chaque décision de l'agent est tracée et rejouable.

## Données et secrets
- Uniquement des données fictives (`Faker`, graine fixe). Aucune donnée personnelle réelle.
- Secrets (clé API Anthropic, clés de la boutique) en variables d'environnement, jamais lus, affichés ni commités. Modèle : `.env.example`.
- Les tests automatisés n'appellent jamais le vrai modèle.
- Ni nom de personne ni budget dans le dépôt.

## Langue et conventions
- Documentation, interface et messages utilisateur en français, via les catalogues de traduction (aucun texte d'interface en dur). Identifiants du code en anglais.
- Python 3.12, typage complet, `ruff`, `pytest`.
- Git : une branche par tâche (`feat/e1-1-…`, `docs/…`), un worktree si une autre branche a des modifications en cours, commits courts `type(portée): message`.

## Commandes
- `pip install -e ".[dev]"` : installation.
- `pytest` : tests. `ruff check . && ruff format --check .` : qualité.
- `uvicorn --factory atelier.main:create_app --reload` : serveur (à partir de la tâche 1.1).
- Serveur factice de la boutique : voir `tools/boutique-mock/README.md`.

## Commandes de session
`/jalon` (état de l'étape), `/tache` (démarrer une tâche), `/nouvel-adr`, `/revue` (revue avant commit, via le sous-agent `reviewer`).
