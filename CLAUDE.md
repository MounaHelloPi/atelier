# CLAUDE.md : agent de pilotage d'un atelier de confection

Système qui pilote un atelier de confection de 12 personnes au maximum, de l'ordre de fabrication à l'entrée en stock : un seul agent construit le plan, le code le vérifie, la propriétaire le valide. Principe : l'ambiance de l'atelier doit être douce et efficace.

## Sources de vérité (à lire avant toute tâche)
- `SPEC.md` : périmètre, rôles, parcours, ordre de construction.
- `docs/adr/` : décisions d'architecture. Une décision acceptée ne se contredit pas sans nouvel ADR.
- `docs/planification.md` : tâches de l'étape en cours, avec critères d'acceptation.
- `docs/annexes/openapi-atelier.yaml` : copie du contrat de la boutique (mise à jour seulement quand un ticket l'annonce).
- `docs/glossaire.md` : vocabulaire. Le respecter dans le code, les routes et les écrans.

Les décisions de la section « Décisions de la propriétaire » priment sur `SPEC.md`, les ADR et la planification tant qu'elles n'y sont pas reportées. Signaler tout écart trouvé.

## État
Données fictives. Étape en cours : **3, eval et chat avec l'agent** (étape 1 : reste l'essai de la tâche 1.9 ; étape 2 fusionnée). Repère : parcours simple essayé par la propriétaire le 20 décembre 2026. Démo le 15 janvier 2027. Mettre à jour cette ligne à chaque changement d'étape.

## Décisions de la propriétaire (11 décembre 2026)
- **Pas d'évaluation individuelle** : ni évaluation à 30 jours, ni rendement, retard ou classement par ouvrière. L'étape 4 montre les blocages et leur cause (machine, matière, consigne, absence…). « Machine » reste une simple cause, sans table des machines.
- **Pas de coefficient de rendement pour les débutantes** : même temps estimé pour toutes, puis la médiane après 5 lots.
- **Hors périmètre de la démo** : pause sur consigne, première pièce bloquante gérée par l'outil, classes et seuils de défauts (un seul type de défaut, puis retouche ou rebut), écran d'édition des règles avec bouton « Tester ».
- **Réduits** : l'eval est un script d'une dizaine de cas ; le mode démo contient une semaine de données fictives.
- **Boutique suspendue jusqu'à la démo** (pas arrêtée) : garder ce qui est fusionné, ne pas y ajouter de travail. La démo doit pouvoir tourner sans elle (serveur factice ou réglage).
- **SQLite jusqu'à la démo** : pas de migration PostgreSQL avant.
- **Chat d'abord (12 décembre 2026, ADR 0025)** : la propriétaire gère l'atelier par le chat avec l'agent ; l'agent délègue au code ce qui est déterministe. Les formulaires servent en cas de panne de l'agent.

## Règles de travail
1. Une seule étape à la fois. Une idée hors étape va dans `docs/planification.md` (section « Idées »), pas dans le code.
2. Pour chaque étape : proposer un plan (fichiers, tests, ADR) et attendre la validation. Ensuite, enchaîner les tâches de l'étape sans redemander, tests d'abord.
3. Une branche et une pull request par tâche. Pousser les branches et ouvrir les PR ; jamais de push direct sur `master` ; seule la porteuse du projet fusionne.
4. Toute décision d'architecture ou de dépendance nouvelle passe par un ADR (`/nouvel-adr`), « Proposé » jusqu'à la fusion de sa PR.
5. Lire les tickets ouverts au démarrage et entre deux tâches. Finir chaque session par le compte rendu décrit plus bas.
6. Définition de terminé : critères d'acceptation vérifiés, `pytest` et `ruff check` verts, docs et planification à jour, aucun secret dans le dépôt.
7. Si une consigne est ambiguë ou contredit un ADR : poser la question, ne pas deviner.

## Décider seul ou demander
**Décider seul**, continuer, et noter le choix « décidé par Claude » dans la PR et dans `docs/CHOIX.md` (tout choix nouveau ou modifié y va) :
- tout choix technique réversible qui respecte la SPEC et les ADR (noms, structure, tests, découpage des tâches d'une étape validée, documentation) ;
- une dépendance nouvelle, avec son ADR dans la PR.

**Demander avant d'agir**, seulement si :
- une règle métier est absente, ambiguë ou à changer ;
- le contrat entre projets est concerné ;
- la sécurité, les secrets ou les données personnelles sont en jeu ;
- l'action est irréversible (suppression de données, réécriture d'historique) ;
- il faut une dépense ou une action manuelle de la porteuse du projet ;
- une fonctionnalité serait retirée, reportée ou ajoutée hors de la SPEC ;
- il s'agit du plan d'une nouvelle étape.

**Pour demander :** une seule demande par compte rendu (section « Pour moi »), avec options et recommandation ; les autres vont dans `docs/A-FAIRE.md`, par priorité. Continuer le travail qui n'en dépend pas.

**PR :** ne jamais attendre une fusion. Si la tâche suivante dépend d'une PR ouverte, partir de sa branche et indiquer l'ordre de fusion.

**Accès bloqué :** ne pas contourner ; le signaler dans le rapport.

**Priorité :** parcours ordre → plan validé → lot → entrée de stock, fonctionnel en local au 20 décembre 2026, sans dépendre de la boutique.

## Compte rendu de fin de session
Lectrice : tech lead Java. Elle veut suivre et comprendre les choix métier et techniques, comment s'élabore un projet Python et comment se construit un agent.

En français, 40 lignes au plus, dans cet ordre :
1. **Situation** (3 lignes) : où on en est, ce qui a changé, la suite (dont les PR à fusionner, dans l'ordre).
2. **Pour moi** : une seule demande, soit une action (15 min au plus, durée indiquée), soit une question (options, recommandation). Sinon « Rien ». Les autres vont dans `docs/A-FAIRE.md`, par priorité.
3. **Choix techniques** : choix | alternative écartée | raison | fichier. Inclure tout choix qui remplit au moins un critère :
   - change l'architecture, un composant, une dépendance ou un service externe ;
   - a un effet sur la fiabilité, la sécurité, les données, la performance, le coût ou l'exploitation ;
   - est difficile ou coûteux à annuler ;
   - introduit un concept ou un principe à comprendre ;
   - vient d'une valeur par défaut qui a un de ces effets.
   Exclure les détails d'écriture remplaçables sans effet sur ces points. En cas de doute, inclure en une ligne.
4. **Choix métier** : avant → après.
5. **Python et agent** : un seul concept nouveau, 10 lignes au plus, avec le fichier où le voir.
6. **Vérifié / non vérifié** (dont les écarts avec les specs).

Aucune demande hors de la section 2. Quand la lectrice écrit « reprise » : sections 1 et 2 seulement, sans rien lancer.

## Rôles
Propriétaire (saisit, valide, contrôle, règle) et ouvrières (pointent par code). Aucun nom en dur.

## Invariants de l'agent (non négociables)
- Un seul agent. Il propose, la propriétaire décide : chaque plan et chaque mise à jour sont validés par elle.
- L'agent construit le plan à partir des règles en français ; le code vérifie le plan (absentes, compétences, ordre des opérations, lots oubliés ou en double, lot en cours non déplacé) ; un plan refusé n'est jamais affiché.
- L'agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités, entrées et sorties validées par Pydantic.
- L'agent ne reçoit que des codes d'ouvrières, jamais de nom.
- Interdits à l'agent : payer, commander, publier, modifier des heures, noter ou classer une ouvrière, sanctionner, licencier.
- Les calculs (totaux, durées, médianes, blocages) se font en code, pas par le modèle.
- Les règles se modifient dans le dépôt, pas à l'écran ; toute modification passe le script d'eval avant fusion. Chaque décision de l'agent est tracée et rejouable.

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
- `python -m tools.eval` : eval des consignes, avec le vrai modèle (`tools/eval/README.md`) ; `--a-blanc` pour vérifier les cas sans appel.
- `uvicorn --factory atelier.main:create_app --reload` : serveur (à partir de la tâche 1.1).
- Serveur factice de la boutique : voir `tools/boutique-mock/README.md`.

## Commandes de session
`/jalon` (état de l'étape), `/tache` (démarrer une tâche), `/nouvel-adr`, `/revue` (revue avant commit, via le sous-agent `reviewer`).
