# CLAUDE.md : agent de pilotage d'un atelier de confection

Système qui pilote un atelier de confection de 12 personnes au maximum, de l'ordre de fabrication à l'entrée en stock : le code construit et vérifie le plan, la propriétaire le valide, un seul agent traduit ses demandes en texte libre (ADR 0038). Principe : l'ambiance de l'atelier doit être douce et efficace.

## Sources de vérité (à lire avant toute tâche)
- `SPEC.md` : périmètre, rôles, parcours, ordre de construction.
- `docs/FEUILLE-DE-ROUTE.md` : la seule liste de priorités, avant et après la démo.
- `docs/adr/` : décisions d'architecture. Une décision acceptée ne se contredit pas sans nouvel ADR.
- `docs/planification.md` : tâches de l'étape en cours, avec critères d'acceptation.
- `docs/annexes/openapi-atelier.yaml` : copie du contrat de la boutique (mise à jour seulement quand un ticket l'annonce).
- `docs/archive/` : documents remplacés ; ne pas s'en servir comme spécification.
- `docs/glossaire.md` : vocabulaire. Le respecter dans le code, les routes et les écrans.

Les décisions de la section « Décisions de la propriétaire » priment sur `SPEC.md`, les ADR et la planification tant qu'elles n'y sont pas reportées. Signaler tout écart trouvé.

## État
Données fictives. Étape en cours : **7, planification autonome** (`docs/planification.md`), à démontrer le 15 janvier 2027. Étapes 1 à 4 terminées, sauf l'essai de la 3.10 par une personne qui ne connaît pas l'outil ; étape 6 terminée, répétition connectée dans Docker réussie le 25 décembre 2026 ; 6 bis après la démo. Mettre à jour cette ligne à chaque changement d'étape, et `docs/FEUILLE-DE-ROUTE.md` à chaque changement de priorité.

## Décisions de la propriétaire (11 décembre 2026)
- **Pas d'évaluation individuelle** : ni évaluation à 30 jours, ni rendement, retard ou classement par ouvrière. L'étape 4 montre les blocages et leur cause (machine, matière, consigne, absence…). (« Machine, simple cause » : remplacé le 23 décembre, voir plus bas.)
- **Pas de coefficient de rendement pour les débutantes** : même temps estimé pour toutes, puis la médiane après 5 lots.
- **Hors périmètre de la démo** : pause sur consigne, première pièce bloquante gérée par l'outil, classes et seuils de défauts (un seul type de défaut, puis retouche ou rebut), écran d'édition des règles avec bouton « Tester ».
- **Réduits** : l'eval est un script simple, hors CI (39 cas) ; le mode démo contient une semaine de données fictives.
- **Boutique suspendue jusqu'à la démo** (pas arrêtée) : garder ce qui est fusionné, ne pas y ajouter de travail. La démo doit pouvoir tourner sans elle (serveur factice ou réglage).
- **PostgreSQL dès maintenant (24 décembre 2026, ADR 0048, remplace « SQLite jusqu'à la démo »)** : volume Docker persistant. Seul moteur, tests et outils compris (ADR 0054).
- **Chat (12 décembre 2026, ADR 0025)** : une seule conversation, à l'accueil et sur tous les écrans de la propriétaire. Le principe « formulaires en cas de panne » est remplacé le 22 décembre (ADR 0038) : tout se fait aussi par formulaire, sans agent.
- **Authentification avant la démo (21 décembre 2026, ADR 0034, remplace la décision du 5 décembre 2026 « pas d'authentification avant la démo locale »)** : version allégée codée (étape 6, vérifiée en répétition Docker) : connexion de la propriétaire par mot de passe, pointage et grand écran publics, contrôle d'origine des POST. Le reste (jeton CSRF, délai progressif, plusieurs comptes…) à l'étape 6 bis, obligatoire avant toute donnée réelle sur internet.
- **Décisions du 13 décembre 2026** :
  - Pointage sur le poste seul jusqu'à l'authentification (ports liés à `127.0.0.1`).
  - Quantité coupée supérieure à la commande : à l'envoi, la propriétaire choisit d'envoyer la commande seule ou tout ; le surplus reste à l'atelier et l'ordre se termine. L'enquête sur le surplus est hors périmètre.
  - Pièces abîmées ou retouches saisies par erreur : « Annuler la dernière saisie » tant que la retouche n'a pas commencé, l'annulation tracée au journal.
  - Échéance déjà passée : refusée aussi dans le formulaire, comme dans le chat.
  - Causes de blocage sur l'écran de la propriétaire seulement, pas au grand écran.

- **Décisions du 22 décembre 2026 (ADR 0038 et 0039)** :
  - Le code construit le plan ; tout se fait par formulaire, sans agent ; l'agent sert au texte libre et passe par le même code. Remplace « formulaires en cas de panne » du 12 décembre.
  - L'agent propose un lot (faits, plan, effets de bord), simulé ; rien n'est enregistré avant la validation ; le lot est annulable.
  - L'agent peut proposer un départ ou une arrivée à l'heure actuelle, jamais une heure passée.
  - (Règle « même ouvrière pour tout le lot » : retirée le 24 décembre, voir plus bas.)
  - Session de la propriétaire close après inactivité ; un pointage ne la ferme pas (ADR 0040).
  - (Page GitHub Pages, une simulation de planification : retirée le 25 décembre, l'atelier d'essai sur internet la remplace.)
  - Écrans, critère n° 1 : une personne peu habituée à l'informatique s'en sort seule ; n° 2 : la propriétaire est une femme de terrain, donc clair au premier regard et peu d'étapes. Un état ne ressemble jamais à un bouton.
- **Décision du 23 décembre 2026** : la propriétaire peut toujours voir les lots dans une liste de tâches ; la commande regroupe ses lots, comme un « epic » dans Jira. Aucune ouvrière nommée dans cette liste.
- **Machines (23 décembre 2026, ADR 0043)** : l'atelier note ses machines ; une panne arrête une opération seulement si aucune autre machine ne la fait.
- **Ouvrière et machine (25 décembre 2026, ADR 0056)** : en cas de panne, celle qui a la machine est notée « Sans tâche » si elle n'a rien d'autre, et ses lots de ce travail, même celui en cours, retournent à « À faire » ; rien n'est redonné tout seul.
- **Machines partagées par le plan (25 décembre 2026, ADR 0060)** : l'ouvrière choisie à l'écran « Machines » est l'habitude, reprise chaque jour. La préparation du plan décide de la machine de chacune, et s'écarte de l'habitude si besoin ; une machine ne va qu'à une ouvrière par plan. La propriétaire peut changer la machine du jour sans toucher à l'habitude.
- **Temps prévu par ouvrière (25 décembre 2026, ADR 0061)** : le plan montre à la propriétaire seule le temps estimé de chaque lot et le total par ouvrière. Une journée fait 7 h 30 sans les pauses ; au-delà, l'écran le signale. Jamais de temps réel par ouvrière. Un lot commencé compte pour ce qui reste (1er janvier 2027, ADR 0070).
- **Prénoms à la place des codes (25 décembre 2026, ADR 0062)** : à l'écran et chez l'assistant ; plus aucun texte refusé à cause d'un prénom, qui part donc chez Anthropic. Le code ne sert qu'à pointer.
- **Fournisseur isolé et API gratuites de secours (25 décembre 2026, ADR 0063)** : le métier ne connaît que `llm/port.py`. Claude d'abord ; Gemini, OpenRouter puis NVIDIA (ADR 0069) s'il ne répond pas, seulement si leur clé est donnée, après une eval, et avec des données fictives. La propriétaire peut choisir un autre modèle dans « Paramètres », parmi ceux dont la clé est donnée ; il est alors essayé en premier (ADR 0065). Un secours sans clé y est montré « Clé manquante » (ADR 0071).
- **Une seule base (24 décembre 2026, ADR 0049, remplace les deux bases de l'ADR 0044)** : l'atelier réel est rempli avec des données de départ ; le mode démo ne change que l'affichage du compteur de l'assistant (contexte, tokens, coût estimé, outils).
- **Une seule version (24 décembre 2026, ADR 0052)** : pas de plan B ; l'atelier démontré est l'atelier final (PostgreSQL, connexion). Aucun réglage ne coupe la connexion ni ne change la date. La seule différence pendant la démo : le compteur de l'assistant affiché. Raisonner sur l'application finale, jamais sur un secours pour la démo.
- **Pas d'auto-apprentissage (24 décembre 2026, ADR 0053)** : ni rapport des écarts, ni règle proposée par l'agent, ni règle « même ouvrière pour tout le lot ». Refuser un plan en disant ce qui ne va pas reste (ADR 0050), « un lot change trop de mains » compris.
- **Atelier d'essai sur internet (25 décembre 2026, ADR 0057)** : données fictives seulement, pour essayer sans être devant le poste (`docs/hebergement.md`). La démo reste sur le poste.
- **Pas d'écran Soucis (24 décembre 2026, ADR 0045)** : un souci se note par le formulaire de l'écran concerné (« Machines », « Ouvrières », « À faire ») ou se dit à l'assistant.
- **Corriger, suspendre ou annuler une commande (26 décembre 2026, ADR 0067)** : par formulaire, même lancée. Annulée, tout s'arrête tout de suite, lots commencés compris ; les pièces finies pas encore envoyées restent à l'atelier.
- **Corriger ou retirer une ouvrière, renommer un article ou une opération (1er janvier 2027, ADR 0068)** : par formulaire. Une ouvrière retirée n'est pas effacée : son travail est à redonner, et elle peut revenir.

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

**Pour demander :** une seule demande par compte rendu, à la fin, avec options et recommandation ; les autres vont dans `docs/A-FAIRE.md`, par priorité. Continuer le travail qui n'en dépend pas.

**PR :** ne jamais attendre une fusion. Si la tâche suivante dépend d'une PR ouverte, partir de sa branche et indiquer l'ordre de fusion.

**Accès bloqué :** ne pas contourner ; le signaler dans le rapport.

**Priorité :** l'ordre de `docs/FEUILLE-DE-ROUTE.md`. La démo du 15 janvier 2027 passe avant tout le reste, et doit tourner sans la boutique.

## Compte rendu de fin de session
Lectrice : tech lead Java, qui découvre Python et la construction d'un agent.

En français, comme on parle à une collègue : quelques phrases simples, 10 lignes au plus, sans rubriques, sans tableau, sans numéros. Dire :
- ce qui marche maintenant, et ce qui n'a pas été vérifié ;
- le choix important de la session et sa raison, s'il y en a un (le détail va dans `docs/CHOIX.md`) ;
- les PR à fusionner, dans l'ordre ;
- pour finir, une seule demande, s'il y en a une, avec une recommandation.

Expliquer une notion de Python ou d'agent en une phrase, seulement si elle aide à comprendre. Quand la lectrice écrit « reprise » : où on en est et ce qu'on attend d'elle, en trois phrases, sans rien lancer.

## Rôles
Propriétaire (saisit, valide, contrôle, règle) et ouvrières (pointent par code). Aucun nom en dur.

## Invariants de l'agent (non négociables)
- Un seul agent. Il propose, la propriétaire décide : chaque plan et chaque mise à jour sont validés par elle.
- Le code construit le plan à partir de `regles.txt` (ligne inconnue = erreur, jamais ignorée), puis le vérifie (absentes, compétences, ordre des opérations, lots oubliés ou en double, lot en cours non déplacé, sauf panne de sa machine, ADR 0056) ; un plan refusé n'est jamais affiché.
- L'agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités, entrées et sorties validées par Pydantic.
- L'agent désigne les ouvrières par leur prénom ; le code le traduit en identifiant, et refuse un prénom inconnu ou porté par deux ouvrières (ADR 0062).
- Interdits à l'agent : payer, commander, publier, modifier une heure passée, noter ou classer une ouvrière, sanctionner, licencier.
- Les calculs (totaux, durées, médianes, blocages) se font en code, pas par le modèle.
- Les règles se modifient dans le dépôt, pas à l'écran ; toute modification passe le script d'eval avant fusion. Chaque décision de l'agent est tracée et rejouable.

## Données et secrets
- Uniquement des données fictives (prénoms fictifs dans `starting_data.py`, graine fixe). Aucune donnée personnelle réelle.
- Secrets (clé API Anthropic, clés de la boutique) en variables d'environnement, jamais lus, affichés ni commités. Modèle : `.env.example`.
- Les tests automatisés n'appellent jamais le vrai modèle.
- Ni nom de personne ni budget dans le dépôt.

## Langue et conventions
- Documentation, interface et messages utilisateur en français, via les catalogues de traduction (aucun texte d'interface en dur). Identifiants du code en anglais.
- Python 3.12, typage complet, `ruff`, `pytest`.
- Git : une branche par tâche (`feat/e1-1-…`, `docs/…`), un worktree si une autre branche a des modifications en cours, commits courts `type(portée): message`.

## Commandes
- `pip install -e ".[dev]"` : installation.
- `pytest -n auto` : tests en parallèle, sur PostgreSQL (`docker compose up -d postgres`, ou un autre serveur dans `ATELIER_TEST_DATABASE_URL`). `ruff check . && ruff format --check .` : qualité.
- `python -m tools.eval` : eval des consignes, avec le vrai modèle (`tools/eval/README.md`) ; `--secours gemini` note un modèle de secours ; `--a-blanc` pour vérifier les cas sans appel.
- `uvicorn --factory atelier.main:create_app --reload` : serveur (à partir de la tâche 1.1).
- `python -m atelier.starting_data` : données de départ sur une base vide (ADR 0049).
- Serveur factice de la boutique : voir `tools/boutique-mock/README.md`.

## Commandes de session
`/jalon` (état de l'étape), `/tache` (démarrer une tâche), `/nouvel-adr`, `/revue` (revue avant commit, via le sous-agent `reviewer`).
