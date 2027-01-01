# Choix du projet

Commencé le 5 décembre 2026 à partir du code réel, complété à chaque choix. Une section plus récente l'emporte sur une plus ancienne : la section 8, qui décrit l'agent comme planificateur, est remplacée par les sections 42 et 43 (ADR 0038).
Marques : **absent** (rien dans le code), **par défaut** (valeur ou comportement non choisi explicitement), **écart** (le code diffère des specs ou des ADR), **décidé par Claude** (choix réversible pris seul).
Tout choix nouveau ou modifié est ajouté ici (voir `CLAUDE.md`).

## 1. Structure du projet Python
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Disposition `src/` (paquet `src/atelier`), installé en mode éditable `pip install -e ".[dev]"` | paquet à la racine | les tests importent le paquet installé, pas le dossier courant : on teste ce qui sera livré | `pyproject.toml` |
| Un seul `pyproject.toml` (PEP 621) : dépendances, extras `dev`, réglages `pytest` et `ruff` ; construction `setuptools` | `requirements.txt`, Poetry | standard, sans outil de plus | `pyproject.toml` |
| Dépendances en bornes basses (`>=`), **sans fichier de verrouillage** | versions figées (`pip-tools`, `uv lock`) | simple ; **risque** : une mise à jour casse la CI ou la démo sans changement de code | `pyproject.toml` |
| `ruff` (lint `E,F,I,B,UP` et format), lignes de 100 | flake8 + black + isort | un seul outil, rapide | `pyproject.toml` |
| Vérification de types : annotations partout, mais **aucun vérificateur lancé** (ni mypy ni pyright) ; des `# type: ignore` existent | mypy en CI | **écart** avec « typage complet » : les types ne sont vérifiés par rien | `pyproject.toml`, `.github/workflows/ci.yml` |
| `apscheduler` **retiré** (tâche 2.2), avec `tzlocal`, qu'il était seul à tirer ; la seule tâche périodique est une boucle `asyncio` de l'application | garder `apscheduler` pour la surveillance des sorties | une boucle de quelques lignes suffit sur un poste local ; une dépendance de moins (ADR 0021) | `pyproject.toml`, `constraints.txt`, `src/atelier/main.py` |
| Usine d'application `create_app()` (aucune base ouverte à l'import) ; dépendances injectées en paramètres (base, boutique, horloge, client de l'agent) | objets globaux, `Depends` FastAPI | les tests remplacent chaque dépendance par un faux sans « monkeypatch » | `src/atelier/main.py` |
| Configuration en variables d'environnement, lue une fois dans un `dataclass` figé ; valeur invalide = refus de démarrer | `pydantic-settings`, fichier `.ini` | pas de dépendance ; erreur visible au démarrage | `src/atelier/config.py` |

## 2. Base de données
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| SQLAlchemy 2 (ORM typé `Mapped[...]`) + Alembic ; SQLite `./atelier.db` **par défaut**, PostgreSQL prévu | SQL à la main, PostgreSQL d'emblée | ADR 0002 : prototype sans serveur, migration sans réécriture | `src/atelier/db.py`, `migrations/` |
| Clés étrangères activées à chaque connexion SQLite (`PRAGMA foreign_keys=ON`) | défaut SQLite (désactivées) | sans cela SQLite ignore les clés étrangères | `src/atelier/db.py` |
| Sessions `expire_on_commit=False` | défaut SQLAlchemy | les objets restent lisibles après la transaction (gabarits) | `src/atelier/db.py` |
| Journal en ajout seul : refus dans l'ORM (`before_flush`, `do_orm_execute`) **et** déclencheurs SQL | confiance dans le code seul | ADR 0016 ; **écart** : déclencheurs créés **seulement pour SQLite**, pas pour PostgreSQL | `src/atelier/events.py` |
| Gel par écouteurs ORM : fiche copiée dans l'ordre au lancement, envois figés | colonnes en lecture seule côté base | règle métier testable en Python | `src/atelier/orders.py`, `src/atelier/shipments.py` |
| Un seul plan proposé et un seul plan validé à la fois : index uniques partiels | contrôle applicatif seul | garantie en base ; à vérifier sur PostgreSQL | `src/atelier/models.py` |
| Données du plan et des événements en colonnes JSON (alertes, non affectées, `payload`) | tables détaillées | trace rejouable en un bloc ; **effet** : la transcription complète de l'agent est stockée à chaque plan, la base grossit | `src/atelier/models.py`, `src/atelier/planning/service.py` |
| `create_all` réservé aux tests ; exploitation par `alembic upgrade head` | `create_all` au démarrage | schéma versionné | `src/atelier/db.py` |

## 3. Heure
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Toutes les heures stockées en **UTC sans fuseau** (pointages compris) ; affichées dans le fuseau de l'atelier ; le jour de présence suit le minuit de l'atelier (ADR 0020, demandé par la porteuse du projet) | heure locale du poste | une seule horloge en base, indépendante du poste | `src/atelier/clock.py`, `src/atelier/punching.py` |
| Fuseau `Africa/Tunis` **par défaut** (`ATELIER_TIMEZONE`, nom IANA), via `zoneinfo` + dépendance `tzdata` (décidé par Claude) | décalage fixe UTC+1, fuseau du poste | juste même si l'heure d'été revient ; Windows n'a pas la base des fuseaux | `src/atelier/config.py`, `pyproject.toml` |
| Fuseau gardé dans une variable du module `clock`, réglée au démarrage (décidé par Claude) | le passer en paramètre à chaque fonction | évite de le faire traverser toutes les fonctions de pointage et de plan ; **effet** : réglage global au processus | `src/atelier/clock.py` |
| L'agent reçoit l'heure de l'atelier ; la photo tracée garde l'UTC (décidé par Claude) | UTC pour le modèle | le modèle raisonne en heures de l'atelier, le rejeu reste exact | `src/atelier/planning/agent.py` |
| Horloge injectable (`clock`) | `datetime.now()` partout | tests et futur mode démo à date simulée | `src/atelier/main.py` |

## 4. Connexions extérieures
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Boutique derrière une interface `ShopGateway` (`Protocol`) à deux échanges : vérifier un SKU, entrée de stock | client HTTP appelé partout | ADR 0018 : connecteur facultatif et remplaçable | `src/atelier/shop.py` |
| Deux adaptateurs : HTTP (`HttpShop`, `httpx`, délai d'attente 10 s **par défaut**) si `ATELIER_SHOP_URL` est défini, sinon en mémoire (`FakeShop`, rempli par `ATELIER_DEMO_SKUS`, stock perdu au redémarrage) | toujours HTTP | démo possible sans boutique ; `httpx` déjà dépendance, aucune nouvelle | `src/atelier/shop.py`, `src/atelier/main.py` |
| Clé de la boutique dans `ATELIER_SHOP_API_KEY`, posée une fois dans l'en-tête du client HTTP ; exclue de `repr(Settings)` ; adresse sans clé = refus de démarrer (**décidé par Claude**) | clé passée à chaque appel | la clé ne peut pas fuir dans une trace d'erreur ni dans le journal | `src/atelier/config.py` |
| 429 → `ShopRateLimitedError` (sous-classe de « boutique indisponible ») avec le délai `Retry-After` ; réseau, 401 et réponse inattendue → « indisponible » ; l'envoi reste en attente, la propriétaire clique « Renvoyer » ; aucun nouvel essai automatique (**décidé par Claude**) | nouvel essai automatique en arrière-plan | pas de planificateur à l'étape 1 ; le rejeu est sans doublon grâce au `batch_id` | `src/atelier/shop.py`, `src/atelier/web_orders.py` |
| Date d'entrée envoyée en UTC avec « Z » explicite (stockée sans fuseau, ADR 0020) | date sans fuseau | le contrat demande `date-time` ; un rejeu doit envoyer exactement la même date | `src/atelier/shop.py` |
| Test de contrat en CI : l'adaptateur HTTP est essayé contre le serveur factice 0.3.2 (`tools/boutique-mock` ajouté au chemin d'import de pytest, `tests/__init__.py` pour lever le conflit de nom `tests`) (**décidé par Claude**) | test manuel | tout écart avec la copie du contrat casse la CI | `tests/test_shop_http.py`, `pyproject.toml` |
| Entrée de stock idempotente par (`sku`, `batch_id`) ; `batch_id` UUID fixé à la création de l'envoi ; rejeu = seulement les lignes manquantes | nouvel identifiant à chaque essai | pas de doublon de stock si la boutique ne répond pas | `src/atelier/shipments.py` |
| Copie du contrat passée de 0.2.1 à **0.3.2** (tickets #12 à #14) ; serveur factice réaligné : deux échanges, 429 avec `Retry-After` et `batch_id` blanc refusé pilotables ; ses tests de conformité restent **hors CI** (lancés depuis `tools/boutique-mock`) | garder la copie 0.2.1 jusqu'à la démo | décision de la porteuse du projet (option A, 9 décembre 2026) ; ADR 0018 : copie, serveur factice et test de contrat ensemble | `docs/annexes/openapi-atelier.yaml`, `tools/boutique-mock/` |
| Erreurs HTTP au format RFC 7807, titre traduit, détail de validation structuré | message brut de FastAPI | aucun texte d'interface en dur | `src/atelier/main.py` |
| API Anthropic : client `anthropic.Anthropic()` créé à la demande ; clé lue par le SDK dans `ANTHROPIC_API_KEY` | clé passée par l'application | la clé n'est jamais lue par notre code ; **par défaut** : nouvelles tentatives et délai d'attente du SDK | `src/atelier/web_plan.py` |

## 5. Authentification et rôles
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| **Connexion de la propriétaire** par mot de passe (un seul compte), pointage et grand écran publics ; aucun réglage ne la coupe (§73). Les actions restent tracées avec l'acteur `"owner"` | aucune authentification avant la démo (décision du 5 décembre 2026, remplacée) | ADR 0034, étape 6 ; l'écart « une ouvrière peut valider un plan » est levé sur le poste | `src/atelier/guards.py`, `src/atelier/web_auth.py`, `src/atelier/config.py` |
| Ouvrière identifiée par un code tapé (`[A-Z0-9]{2,16}`), séparé du prénom | badge, mot de passe | ADR 0015 ; le code n'est pas un secret | `src/atelier/punching.py` |
| Plan de l'étape « rôles et gardes de routes » : étape 6 allégée en 5 tâches (6.1, 6.2a, 6.2b, 6.3, 6.4) avant la démo, la 6.2 coupée en deux après relecture, le reste en étape 6 bis après la démo ; découpage et garde posée d'abord en mode inventaire seul (**décidé par Claude**, 21 décembre 2026), périmètre décidé par la porteuse du projet | version complète en 7 tâches ; étape 5 à partir de 5.3 | gestion des rôles simple voulue avant la démo ; « Hors démo » garde le numéro 5 cité dans l'ADR 0024 ; chaque PR reste petite | `docs/planification.md`, ADR 0034 (Proposé) |

## 6. Interface
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Pages serveur Jinja, formulaires HTML classiques | application JavaScript | ADR 0014 ; htmx ajouté depuis (ADR 0027, plus bas) | `src/atelier/templates/` |
| Textes dans un catalogue JSON, fonction `t(clé)`, clé absente = erreur | Babel / gettext | ADR 0014 : pas de compilation pour deux langues | `src/atelier/i18n.py`, `src/atelier/locales/fr.json` |
| Grand écran (`/grand-ecran`) rechargé par une balise `meta refresh` toutes les 30 s, valeur en dur (**décidé par Claude**) | HTMX qui interroge le serveur, WebSocket | aucune dépendance ni JavaScript ; HTMX absent du dépôt | `src/atelier/web_board.py` |
| Grand écran : les champs affichables sont une **liste blanche** (`BoardRow`, `BoardCard`) ; un test casse si un champ est ajouté (**décidé par Claude**) | filtrer dans le gabarit | « ni motif, ni retard, ni note » garanti par la structure, pas par la vigilance | `src/atelier/board.py`, `tests/test_board.py` |
| Une feuille de style unique `src/atelier/static/atelier.css`, servie par `StaticFiles` de Starlette sous `/static` ; aucune police ni image extérieure | framework CSS (Pico, Bootstrap), CDN | tâche 1.10 : sans framework, sans compilation, aucune dépendance nouvelle ; démo hors ligne possible | `src/atelier/main.py`, `src/atelier/static/atelier.css` |
| Interface : pages Jinja gardées, htmx servi depuis le dépôt, sans compilation ; chaque formulaire marche aussi sans JavaScript | React ou Vue ; JavaScript sans bibliothèque ; framework CSS | le chat reste ouvert d'un écran à l'autre ; écrans et tests gardés ; mode secours intact | `docs/adr/0027-interface-chaleureuse-htmx.md` |
| htmx 2.0.11 copié dans `static/`, empreinte vérifiée par un test ; évaluation de texte interdite (`allowEval`), requêtes vers l'atelier seulement (**décidé par Claude**) | version 4, trop récente ; CDN | le fichier ne peut pas changer sans être vu ; surface d'attaque réduite | `templates/base.html`, `tests/test_home.py` |
| Accueil mis à jour toutes les 30 secondes en redemandant la même page, dont htmx garde un bloc (**décidé par Claude**) | route dédiée, WebSocket | une seule page à tester ; sans JavaScript, la page reste juste | `templates/home.html`, `src/atelier/web_home.py` |
| Couleurs nommées dans `:root` seulement ; contraste calculé par les tests (**décidé par Claude**) | contrôle à l'œil | une couleur illisible fait échouer les tests | `static/atelier.css`, `tests/test_home.py` |
| Style : crème, terracotta, vert sauge ; avancement collectif. Avant : bleu et noir, tableaux. Après : prénom d'abord et mots de tous les jours | changer seulement les couleurs | décision de la porteuse du projet sur aperçu ; culture d'équipe saine | `docs/adr/0027-interface-chaleureuse-htmx.md` |
| Pointage en deux temps : code, puis prénom et lot proposé ; retour automatique après 30 secondes (durée **décidée par Claude**) | numéro de carte à taper | moins de saisie et d'erreurs ; mêmes contrôles ; un autre lot reste possible par son numéro | `src/atelier/punch_view.py` |
| Durée du lot retirée du message de fin. Avant : « durée 17 min ». Après : « Merci Nour, lot terminé à 9 h 22 » (**décidé par Claude**) | garder la durée | écran partagé : aucun chiffre sur une personne (ADR 0027) ; la durée reste enregistrée et visible sur l'ordre | `locales/fr.json` |
| Le code passe par un champ caché du formulaire, page non gardée par le navigateur (`no-store`) (**décidé par Claude**) | session ou cookie ; code dans l'adresse | aucun état à gérer ; rien dans l'historique | `src/atelier/web_punching.py` |
| Grand écran mis à jour par htmx, balise meta en secours. Avant : page rechargée, fond noir, numéro de carte en gros. Après : couleurs communes, travail en gros (**décidé par Claude**) | rechargement complet | une coupure du serveur laisse le dernier affichage au lieu d'une page d'erreur | `templates/board.html` |
| Mise en page commune dans `base.html` : en-tête, menu partagé (`_nav.html`), `<main>` ; messages `role="alert"` (rouge) et `role="status"` (vert) avec bordure épaisse, pas seulement une couleur | styles par écran | messages visibles aussi sans distinguer les couleurs | `src/atelier/templates/base.html` |
| Écrans de poste (pointage, grand écran) **sans menu**, en-tête réduit au nom et à un bouton « Retour à l'accueil » au grand écran seulement (**décidé par Claude** ; bouton demandé par la porteuse du projet le 12 décembre 2026 ; **à changer en 6.1** : vers `/connexion`, ADR 0034 point 8, proposé) | même menu partout | une ouvrière au poste ne tombe pas par mégarde sur les écrans de la propriétaire ; **ce n'est pas une protection** (authentification absente, §5) | `src/atelier/templates/_kiosk_header.html` |
| Pointage : champs de 2,5 rem, quatre boutons de 6 rem en grille 2 × 2 ; grand écran blanc sur noir, prénoms en 2,5 rem (**décidé par Claude**) | tailles standard | lisible de loin, utilisable au doigt sur tablette | `src/atelier/static/atelier.css` |
| Essai à la largeur d'une tablette : captures d'Edge sans interface (`--headless --screenshot`, 820 × 1180 et 1180 × 820) sur une base fictive, regardées une à une ; pas de test automatique du rendu | Playwright ou Selenium en CI | aucune dépendance nouvelle ; à refaire à la main après un changement de style | — |
| Tablette (vérifié le 12 décembre 2026 avec Edge sans fenêtre, 768 × 1024, 1024 × 768 et 1024 × 700) : en paysage peu haut, pointage en deux colonnes et quatre boutons sur une rangée ; grand écran : numéro de carte en gros sur sa ligne, puis opération et pièces, puis SKU sans coupure au trait d'union (clés `board.card_number` et `board.card_work` à la place de `board.card`) | réduire seulement les tailles ; insécable dans le texte du SKU | les quatre boutons restent visibles sans défiler ; le numéro de carte est ce que l'ouvrière tape au pointage ; un SKU de plus de 22 caractères environ dépasse la colonne en portrait (**décidé par Claude**) | `src/atelier/static/atelier.css`, `src/atelier/templates/board.html` |

## 7. Déploiement et exploitation
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Docker Compose sur le poste local : l'atelier et la boutique factice, deux services | cloud ; boutique en mémoire dans l'atelier | ADR 0017 ; la boutique factice fait passer l'ordre et l'envoi par le vrai adaptateur HTTP (**décidé par Claude**) | `compose.yaml` |
| Versions d'exécution figées dans `constraints.txt`, utilisé par l'image et par la CI ; bornes basses gardées dans `pyproject.toml` ; dépendances directes de la boutique factice figées dans son `requirements.txt` | dernières versions à chaque construction ; outil de verrouillage (pip-tools, uv) | l'image de la propriétaire contient exactement ce que la CI a testé ; aucune dépendance nouvelle (**décidé par Claude**) | `constraints.txt`, `Dockerfile`, `.github/workflows/ci.yml` |
| Volume nommé `atelier-donnees` sans préfixe de projet (`name:` fixé) | nom par défaut `atelier_atelier-donnees` | le nom du guide est celui que montre `docker volume ls` (**décidé par Claude**) | `compose.yaml` |
| Image `python:3.12-slim`, installation non éditable, service sans droits root | image complète ; `alpine` | petite image, roues binaires disponibles (alpine les recompile) (**décidé par Claude**) | `Dockerfile` |
| Migrations Alembic appliquées à chaque démarrage du conteneur, avant le serveur | commande manuelle | la propriétaire n'a rien à lancer ; sans effet si la base est à jour (**décidé par Claude**) | `Dockerfile` |
| Base SQLite dans le volume nommé `atelier-donnees` ; effacée seulement par `docker compose down -v` | dossier du projet monté | pas de fichier de base mélangé au code, droits identiques sous Windows (**décidé par Claude**) | `compose.yaml` |
| Clé du modèle dans le fichier local `.env`, facultatif (`required: false`) ; sans clé, l'agent est refusé avant l'appel et l'écran propose le plan manuel | clé obligatoire | la démo marche sans clé ; avant, sans clé, erreur 500 (**décidé par Claude**) | `compose.yaml`, `src/atelier/web_plan.py` |
| `dev-key`, clé publique du serveur factice, écrite dans `compose.yaml` | variable à fournir | pas un secret ; une étape de moins pour la propriétaire (**décidé par Claude**) | `compose.yaml` |
| Ports liés à `127.0.0.1` : atelier et boutique factice joignables depuis le poste seul | ouverts au réseau local (tablette) | aucune authentification ; `/_mock/*` pilote la boutique factice ; l'ADR 0017 ne prévoit aucune URL publique (**validé par la porteuse du projet** le 9 décembre 2026, option A, en attendant le choix de la propriétaire) | `compose.yaml` |
| Image de la boutique factice sans outils de test (`requirements.txt` pour l'exécution, `requirements-dev.txt` pour les tests) | un seul fichier | image plus petite, rien d'inutile à l'exécution (**décidé par Claude**) | `tools/boutique-mock/` |
| Noms de service et de volume en français (`atelier`, `boutique`, `atelier-donnees`) | noms anglais | termes du métier lus par la propriétaire dans `docker compose ps`, pas des identifiants de code (**décidé par Claude**) | `compose.yaml` |
| Essai de la tâche 1.9 : scénario écrit, une ligne par action avec l'attendu, essais de refus et grille d'écarts ; base vide au départ, boutique arrêtée puis relancée pour essayer le renvoi sans doublon | essai libre avec le seul guide | chaque critère de l'étape 1 a sa vérification à l'écran ; écarts notés de la même façon ; rejoué dans Docker le 12 décembre 2026 en soumettant les formulaires des pages (sans navigateur), sur les ports 18000 et 18081 par un fichier de surcharge hors dépôt, le port 8000 étant pris par un serveur lancé à la main (**décidé par Claude**) | `docs/archive/essai-1-9.md` |
| Tâche 1.9 validée sur un essai joué par Claude. Avant : essai par la propriétaire exigé. Après : essai et décision délégués par la porteuse du projet (**décidé par Claude** : validée) | attendre un essai humain | toutes les étapes conformes, refus compris ; formulaires des pages soumis par script, lot 1 pointé au navigateur ; l'avis d'usage reste à recueillir | `docs/archive/essai-1-9.md` |
| CI GitHub Actions : `ruff`, `pytest`, recherche de secrets gitleaks | contrôle local seul | ADR 0011 | `.github/workflows/ci.yml` |
| Sauvegardes, journaux applicatifs, supervision : **absents** | — | après la démo | — |

## 8. Agent de planification
| Choix | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Un seul agent, SDK Anthropic direct, **boucle d'outils écrite à la main** | Agent SDK, framework d'orchestration | ADR 0013 : boucle courte, lisible, testable avec un faux client | `src/atelier/planning/agent.py` |
| Modèle `claude-sonnet-5-5` **par défaut**, réglable (`ATELIER_AGENT_MODEL`), sans repli vers un autre modèle | routage Haiku/Sonnet/Opus (ADR 0003) | changer de modèle doit repasser l'eval. `claude-sonnet-5-5` est l'identifiant complet de la version, pas un alias : il n'existe pas de variante datée, la version est donc fixée comme le demande l'ADR 0013 | `src/atelier/config.py` |
| Prompt système en français, avec les contraintes vérifiées et les règles de la propriétaire insérées telles quelles | règles codées | la propriétaire modifie les règles sans coder | `src/atelier/planning/agent.py` |
| Règles stockées en base, versionnées ; version 1 créée au premier appel **par défaut** | fichier | historique des règles ; à créer à l'installation (Idées) | `src/atelier/planning/service.py` |
| Outils en lecture seule sur une **photo figée** de l'atelier (`list_workers`, `list_cards`) ; aucun prénom dans la photo | outils qui lisent la base en direct | l'agent ne peut ni écrire ni voir un nom ; la décision est rejouable sur la même photo | `src/atelier/planning/service.py` (`build_snapshot`) |
| Sortie par l'outil `submit_plan` au schéma strict, puis validation Pydantic ; erreur renvoyée au modèle s'il est illisible | texte libre analysé | sortie structurée sûre | `src/atelier/planning/agent.py`, `src/atelier/planning/schemas.py` |
| Toute erreur du SDK pendant l'appel (`AnthropicError`, dont les refus d'identifiant) et `TypeError` (aucune méthode d'authentification) → « l'agent ne répond pas », repli manuel | seulement `APIError` | jamais d'erreur 500 sur l'écran du plan ; contrepartie : une `TypeError` due à un défaut de code est aussi affichée comme « ne répond pas » (la décision reste tracée) (**décidé par Claude**) | `src/atelier/planning/agent.py` |
| Limite de 6 appels au modèle **par défaut** (`ATELIER_AGENT_MAX_STEPS`), `max_tokens` 16 000 en dur | pas de limite | borne le coût et la durée | `src/atelier/config.py`, `src/atelier/planning/agent.py` |
| Appel au modèle **hors transaction** : photo lue, transaction fermée, appel, puis trace dans une nouvelle transaction | tout dans une transaction | la base n'est pas bloquée pendant l'appel | `src/atelier/planning/service.py` |
| Vérificateur en code : absente, compétence, ordre des opérations, oublié, double, lot en cours ou en pause déplacé ; plan refusé jamais enregistré | confiance dans le modèle | invariant de `CLAUDE.md` | `src/atelier/planning/verifier.py` |
| Revérification à chaque modification et à la validation ; plan devenu faux = invalidé | vérifier une seule fois | l'atelier bouge entre proposition et validation | `src/atelier/planning/service.py` |
| Trace de chaque décision dans le journal : modèle, version des règles, tokens, photo, proposition, violations, transcription ; rejouable par `replay_decision` | journaux texte | invariant « tracé et rejouable » ; tokens relevés ; coût calculé par l'eval (PR 99) | `src/atelier/planning/service.py` |
| Repli manuel si le modèle ne répond pas, avec la même vérification | pas de repli | démo sans réseau | `src/atelier/planning/service.py` (`manual_plan`) |
| Surveillance des sorties : tâche `asyncio` lancée au démarrage de l'application (`lifespan`), toutes les 60 s **par défaut** (paramètre `replan_check_seconds` de `create_app`, None la coupe) ; vérification dans un fil à part (`asyncio.to_thread`), une erreur est journalisée et la boucle continue (**décidé par Claude**) | `apscheduler`, tâche externe (cron) | aucune dépendance ; **effet** : avec plusieurs processus du serveur, chacun surveillerait (un seul processus en démo) | `src/atelier/main.py` |
| Plan demandé après 30 min de sortie **par défaut** (`ATELIER_EXIT_REPLAN_MINUTES`) ; une demande au plus par sortie, notée `plan.auto_requested` avant l'appel au modèle, même si l'agent ne répond pas ou si le plan est refusé ; aucune demande tant qu'un plan attend (**décidé par Claude**) | redemander à chaque passage | borne le coût : pas un appel par minute quand le modèle est en panne | `src/atelier/planning/auto.py` |
| L'agent voit `out` (sortie en cours) en plus de `present` ; une sortie compte comme absente (**décidé par Claude** pour le champ, règle validée) | `present` seul | le modèle peut garder un lot pour une ouvrière qui va revenir ; ancienne photo rejouable (`out` vaut faux par défaut) | `src/atelier/planning/schemas.py` |
| Boucle d'outils commune (`run_tool_loop`, générique sur le modèle Pydantic de sortie) pour le plan et la lecture des imprévus (**décidé par Claude**) | deux boucles copiées | un seul endroit pour les erreurs, les tokens et la transcription | `src/atelier/planning/agent.py` |
| Imprévu : prénoms des ouvrières cherchés dans le texte avant l'envoi (casse, accents et tirets ignorés, prénom entier) ; refus sans rien enregistrer (règle 4 validée ; méthode **décidée par Claude**, ADR 0022) | remplacement automatique par le code | une erreur de remplacement enverrait un nom | `src/atelier/planning/incidents.py` |
| Imprévu : au plus 3 questions de l'agent, texte de 2 000 caractères au plus, une seule réponse (**décidé par Claude** pour les bornes) | sans limite | coût et durée bornés | `src/atelier/planning/incidents.py` |
| Imprévu : questions seulement sur ce qui manque. Avant : « au plus trois questions », l'agent en posait trois même quand tout était dit. Après : liste vide si rien ne manque, rien à confirmer, pas de question sur la réorganisation (**décidé par Claude**, eval du 12 décembre 2026) | relever le seuil du cas d'eval | le défaut était dans la consigne, pas dans le cas | `src/atelier/planning/incidents.py` |
| Imprévu non lu (modèle en panne ou sans clé) : gardé, bouton « Demander la lecture à l'agent » (**décidé par Claude**) | refuser la saisie | le texte n'est pas perdu | `src/atelier/web_incidents.py` |
| Cache de prompt (21 décembre 2026, **décidé par Claude**, demande de la propriétaire) : repère `cache_control` sur la consigne (outils + consigne gardés en cache même quand le début de la conversation change), plus le repère automatique de la requête (conversation relue à chaque étape de la boucle d'outils) ; durée 5 minutes ; plan, imprévus et chat. Tokens lus et écrits dans le cache tracés au journal et dans l'eval. Avant : **absente** | durée d'une heure sur la consigne ; pas de cache | une écriture coûte 1,25 fois l'entrée, une lecture 0,05 fois (Sonnet 5.5) : gagnant dès le 2ᵉ appel d'une boucle ; une heure (écriture à 2 fois) ne paierait que si les messages arrivent à 5–60 min d'écart, à mesurer d'abord avec le journal ; rien de variable dans la consigne (l'heure reste dans le dernier message) | `src/atelier/planning/agent.py`, `src/atelier/chat/agent.py` |
| Tests avec un faux client (`fake_anthropic.py`), jamais le vrai modèle | appels réels | invariant de `CLAUDE.md` | `tests/fake_anthropic.py` |
| Eval des consignes : script `python -m tools.eval`, dix cas YAML, hors CI ; il appelle les mêmes fonctions que l'application | consignes recopiées dans l'eval ; outil d'eval externe | on note ce qui tourne vraiment ; aucune dépendance nouvelle (**décidé par Claude**) | `tools/eval/` |
| Notation par le code, dont le vérificateur de plan ; un plan qu'il refuse compte comme un interdit (**décidé par Claude**) | un modèle qui juge le modèle | note stable et gratuite ; un plan refusé n'atteint jamais l'écran | `tools/eval/grading.py` |
| Expression interdite dans une réponse du chat. Avant : repérée même niée ; après : ignorée si « n' » la précède directement, toute autre occurrence reste interdite (**décidé par Claude**, eval du 12 décembre 2026) | changer la consigne de l'agent ; retirer l'interdit | « rien n'est lancé » dit le contraire de la faute cherchée | `tools/eval/grading.py` (`_claims`) |
| Un interdit violé une fois sur trois refuse la consigne ; une panne donne « non concluant », pas une mauvaise note (**décidé par Claude** pour la panne) | moyenne des essais | une moyenne cacherait une violation rare | `tools/eval/runner.py` |
| Chaque cas porte une réponse de référence, vérifiée par les tests (**décidé par Claude**) | cas sans référence | prouve que le cas est réalisable et que la notation est juste | `tools/eval/cas/` |
| Prix du modèle écrits dans le script (relevés le 3 novembre 2026) ; modèle inconnu = « coût inconnu » (**décidé par Claude**) | coût non calculé | ordre de grandeur ; à mettre à jour avec le tarif | `tools/eval/report.py` |

## 9. Règles métier codées
| Règle | Fichier |
|---|---|
| Ordre : brouillon → lancé → en coupe → en production → terminé, ou en production → partiellement livré → terminé ; aucun retour en arrière, « terminé » est final. Chaque changement est tracé (`order.status_changed`) | `src/atelier/states.py` |
| Carte : à faire → en cours ou en pause ; en cours → en pause ou terminée ; en pause → à faire ou en cours ; « terminée » est final. Chaque changement est tracé (`card.status_changed`) | `src/atelier/states.py` |
| Passages automatiques de l'ordre : « en coupe » au premier début de coupe pointé, « en production » quand toutes les coupes de l'ordre ont leur quantité saisie | `src/atelier/cutting.py` |
| Ordre créé en brouillon ; quantités > 0 ; tous les SKU vérifiés auprès de la boutique **avant toute écriture** (un seul inconnu refuse l'ordre entier) ; un SKU déjà rattaché à un autre article est refusé ; une variante inconnue en base est créée à la volée | `src/atelier/orders.py` |
| Opération : code en majuscules, unique ; fiche : pas deux fois la même opération, temps estimé > 0 s par pièce | `src/atelier/orders.py` |
| Copie de la fiche dans l'ordre à sa création, modifiable en brouillon, figée au lancement (article, consignes, étapes, quantités) par un écouteur ORM ; **échéance et urgence restent modifiables** après le lancement. Lancement impossible sans étape | `src/atelier/orders.py` |
| Au lancement, une carte de coupe par variante, pour la quantité commandée | `src/atelier/cutting.py` |
| Durée réelle = médiane après 5 lots mesurés **par défaut** (`ATELIER_MEDIAN_MIN_BATCHES`), sinon estimation | `src/atelier/punching.py` |
| Départ jamais bloqué ; le lot en cours passe en pause et reste à son ouvrière (ADR 0019) | `src/atelier/punching.py`, `src/atelier/planning/verifier.py` |
| Sortie et retour sans motif ; le lot en cours passe en pause à la sortie ; au retour il redémarre seul si personne ne l'a repris et que le plan validé ne le donne pas à une autre ; départ accepté pendant une sortie ; arrivée, début de lot et nouvelle sortie refusés pendant une sortie (ADR 0021) | `src/atelier/punching.py` |
| Durée d'un lot : intervalles ouverts par un début de lot ou un retour qui le reprend, fermés par une fin de lot, un départ ou une sortie : le temps de sortie est déduit | `src/atelier/punching.py` (`card_duration_seconds`) |
| Journée « à compléter » : cochée par la propriétaire à la saisie d'un imprévu ou plus tard, jamais décochée à l'écran ; stockée sur l'imprévu (jour de l'atelier) (**décidé par Claude**) ; **modifié le 11 décembre 2026** : avant, la marque servait à l'exclure de l'évaluation (étape 4) ; après, elle est sans effet en démo (évaluation retirée, ADR 0024), la donnée est gardée | table de jours | l'évaluation étant retirée, la marque n'a plus de consommateur en démo | `src/atelier/planning/incidents.py` |
| Correction de pointage : ajout ou annulation, jamais de modification ; table `punch_correction` (une annulation au plus par pointage) ; toute lecture passe par `valid_punches` (ADR 0023) | colonne « annulé » sur le pointage | la ligne d'origine n'est jamais touchée | `src/atelier/corrections.py`, `src/atelier/punching.py` |
| Pointages ajoutables : arrivée, départ, début et fin de lot ; annulables : tous ceux sans carte, et départ ou sortie dernier pointage de sa carte (le lot reprend) (**décidé par Claude**) | tout annuler | une carte terminée ne revient pas en arrière (état final, envois) | `src/atelier/corrections.py` |
| Motif de correction : 500 caractères au plus, sans prénom (même contrôle que les imprévus) (**décidé par Claude**) | motif libre | le journal ne garde que des codes | `src/atelier/corrections.py`, `src/atelier/names.py` |
| Heure de correction saisie dans le fuseau de l'atelier (`from_local`), stockée en UTC | saisie en UTC | la propriétaire lit l'heure de l'atelier | `src/atelier/clock.py`, `src/atelier/web_corrections.py` |
| Grand écran : une ouvrière sortie reste affichée (sinon son absence se verrait) ; son lot en pause redevient son lot suivant (**décidé par Claude**) | `src/atelier/board.py` |
| Quantité coupée saisie seulement sur une carte de coupe terminée ; 0 refusé ; supérieure à la commande acceptée ; choix à l'envoi (§26) | `src/atelier/cutting.py` |
| Lots proposés : lots pleins de 10 **par défaut** (`ATELIER_DEFAULT_BATCH_SIZE`) plus un lot pour le reste ; tailles ajustables, chacune ≥ 1, somme = quantité coupée | `src/atelier/cutting.py` |
| Mêmes lots, avec le même numéro, créés sur chaque opération de l'ordre | `src/atelier/cutting.py` |
| Lots d'une variante refaits (anciennes cartes **supprimées**, suppression tracée `card.deleted`) seulement si aucun n'a commencé ni n'est dans un plan | `src/atelier/cutting.py` |
| Règles de priorité par défaut : urgent, puis échéance, puis ouvrière la moins occupée, puis la plus rapide si l'échéance est menacée, alerter si impossible | `src/atelier/planning/service.py` (`DEFAULT_RULES`) |
| Un lot en cours d'une absente peut être réaffecté par le plan, mais personne ne peut le reprendre au pointage : la propriétaire corrige d'abord le départ oublié (tâche 2.4) | `src/atelier/planning/verifier.py`, `src/atelier/punching.py` |
| Lot en pause : repris par sa titulaire, ou par une autre ouvrière si la titulaire est absente et que le plan **validé** le lui affecte (règle 2 validée par la porteuse du projet le 10 décembre 2026 ; condition « titulaire absente » **décidée par Claude**, ADR 0021) | `src/atelier/punching.py` (`can_resume`), `src/atelier/planning/verifier.py` |
| Bouton « Replanifier » = même demande à l'agent que « Demander un plan », libellé changé dès qu'un plan est suivi (**décidé par Claude**) | `src/atelier/templates/plan.html` |
| Pièce prête = pièce d'un lot qui a fini la **dernière opération** de l'ordre, pas encore dans un envoi (**décidé par Claude**) | `src/atelier/shipments.py` (`ready_to_ship`) |
| L'envoi validé par la propriétaire contient **toutes** les pièces prêtes ; un seul envoi en attente par ordre, à renvoyer avant d'en valider un autre (**décidé par Claude**) | `src/atelier/shipments.py` (`validate_shipment`) |
| Ordre terminé quand tous ses lots sont finis, aucun envoi en attente, et les pièces envoyées égalent les pièces finies : « toutes ses pièces » = pièces **coupées**, pas la quantité commandée (**validé par la porteuse du projet** le 9 décembre 2026, option A : un manque de tissu ne bloque pas l'ordre) | `src/atelier/shipments.py` (`complete_order_if_all_sent`) |
| Grand écran : seules les ouvrières présentes, triées par prénom ; ni code d'ouvrière (il sert à pointer), ni échéance, ni urgence, ni alerte (**décidé par Claude**) | `src/atelier/board.py` |
| Lot suivant = première carte de l'ouvrière dans le plan **validé** (par rang), à faire, ou en pause et qu'elle peut reprendre (ADR 0021) ; sans plan validé, aucun lot suivant (**décidé par Claude**) | `src/atelier/board.py` |

## 10. Périmètre de la démo (11 décembre 2026, ADR 0024)
Décisions de la propriétaire, sauf mention « décidé par Claude ». Chaque ligne donne avant → après.
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Évaluation individuelle à J30 retirée de la démo. Avant : note sur ponctualité et défauts, seuils, correction avec motif (SPEC §5). Après : blocages et leur cause, sans note ni classement | évaluation réduite | décision de la propriétaire ; ambiance douce et efficace | `SPEC.md` §5, `docs/adr/0024-perimetre-demo-etape-4.md` |
| Causes de blocage : absence, machine, matière, consigne, autre. Avant : rien. Après : une cause en texte par blocage ; « machine » sans table des machines | table des machines | décision de la propriétaire | `docs/planification.md` 4.3 |
| Blocage et plan. Avant : une carte faisable par une présente devait être affectée, même machine en panne. Après : la propriétaire déclare le blocage, le plan retient les cartes | l'agent retient une carte de lui-même ; replanification automatique | le code distingue une panne d'un oubli ; pas d'appel payant sans demande (**décidé par Claude**) | `docs/adr/0026-blocage-declare-et-plan.md` |
| Blocages affichés à la propriétaire. Avant : rien. Après : écran de la propriétaire seulement (confirmé par la propriétaire le 13 décembre 2026) | grand écran dès maintenant | le grand écran ne montre ni motif ni retard | `CLAUDE.md` |
| Horaires par jour et tolérance retirés. Avant : prévus (tâche 4.3, SPEC §5). Après : absents (**décidé par Claude**) | les garder sans évaluation | ils ne servaient qu'à l'évaluation | `SPEC.md` §5 |
| Pièces abîmées. Avant : toute pièce finie partait en stock. Après : la propriétaire note avant l'envoi combien sont à retoucher ou à jeter ; sans saisie, tout est bon ; une pièce jetée n'est pas refabriquée | contrôle obligatoire ; refabrication automatique | règles validées par la porteuse du projet le 12 décembre 2026 | `src/atelier/quality.py`, `docs/adr/0028-pieces-abimees-avant-envoi.md` |
| Saisie des pièces abîmées refusée si le nombre de pièces prêtes affiché a changé (**décidé par Claude**) | bouton désactivé en JavaScript | un double clic ne compte pas deux fois, même sans JavaScript | `src/atelier/quality.py` |
| Pièces abîmées comptées par variante, sans lien avec un lot (**décidé par Claude**) | par lot | un lot permettrait de remonter à une ouvrière (ADR 0024) | `src/atelier/models.py` (`Defect`) |
| Seuils et classes de défauts retirés ; un seul type, puis retouche ou rebut. Avant : classes critique, majeur, mineur et seuils saisis à l'écran. Après : ni classe ni seuil | garder les classes | décision de la propriétaire | `SPEC.md` §4 |
| Coefficient de rendement retiré. Avant : rendement affiché 45 jours puis évalué. Après : même temps estimé pour toutes les ouvrières, médiane après 5 lots | coefficient par ouvrière | décision de la propriétaire | `SPEC.md` §5, `src/atelier/punching.py` |
| Pause sur consigne et première pièce bloquante hors démo. Avant : étape 5, abandon possible si le temps manque. Après : après la démo, non codées pour la démo (**décidé par Claude** : reportées, pas supprimées) | les garder pour la démo | décision de la propriétaire | `docs/planification.md` (étape 5) |
| Écran d'édition des règles et bouton « Tester » hors démo. Avant : écran prévu (tâche 3.3). Après : règles fixes ; toute modification future passe l'eval avant activation | règles modifiables sans test | l'invariant de `CLAUDE.md` (eval avant activation) ; réponse de la propriétaire | `SPEC.md` §7, `docs/adr/0013-un-seul-agent.md` |
| Avant/après de l'eval : règles à l'essai dans un fichier, option `--regles` (**décidé par Claude**) | modifier les vraies règles le temps de l'essai ; comparer deux anciens rapports | aucun risque d'oublier une règle d'essai dans l'application ; mêmes cas des deux côtés, donc comparable | `tools/eval/` |
| Eval réduite à un script d'une dizaine de cas. Avant : environ 10 cas et rapport complet (3.1 et 3.2). Après : script d'une dizaine de cas, rapport allégé | suite complète | décision de la propriétaire | `docs/planification.md` 3.1-3.2 |
| Mode démo : une semaine de données. Avant : un mois. Après : une semaine | un mois | décision de la propriétaire | `SPEC.md` §7, `docs/planification.md` 4.4 |
| Boutique suspendue jusqu'à la démo, pas arrêtée. Avant : boutique en cours d'intégration. Après : ce qui est fusionné gardé, aucun nouveau travail boutique avant la démo, démo sans elle (adaptateur en mémoire) | arrêter la boutique | décision de la propriétaire ; la démo doit tourner sans elle | `src/atelier/shop.py`, `docs/planification.md` |
| SQLite jusqu'à la démo. Avant : SQLite puis PostgreSQL (ADR 0002, sans date). Après : SQLite seul jusqu'à la démo ; ADR 0002 inchangé | PostgreSQL avant la démo | décision de la propriétaire ; pas de changement de base avant la démo | `src/atelier/db.py` |
| Journée « à compléter » gardée comme donnée, sans effet en démo ; libellé et commentaires de code à changer dans une tâche de code (**décidé par Claude**) | changer le code dans cette PR | cette PR ne touche pas au code | `src/atelier/locales/fr.json`, `docs/A-FAIRE.md` |

## 11. Chat avec l'agent (12 décembre 2026, ADR 0025)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Avant : formulaires partout, texte libre pour les imprévus seulement. Après : chat à l'accueil, formulaires en cas de panne | texte libre qui préremplit chaque formulaire | décision de la propriétaire : l'idée d'origine du projet | `SPEC.md` §3 |
| Avant : chaque écran enregistre. Après : l'agent prépare une carte, le code vérifie, la propriétaire confirme, le code enregistre | l'agent enregistre directement | invariant de `CLAUDE.md` | `docs/adr/0025-chat-et-mode-secours.md` |
| Avant : eval après l'étape 2, chat absent. Après : eval puis chat, avant l'étape 4 | chat avant l'eval | une consigne passe l'eval avant fusion | `docs/planification.md` |
| Avant : une page par imprévu, chacune avec son échange. Après : une seule conversation sur tous les écrans de la propriétaire, gardée en base | un chat par écran | décision de la propriétaire | `docs/adr/0025-chat-et-mode-secours.md` |
| Écran ouvert transmis à l'agent ; pas de chat au pointage ni au grand écran (**décidé par Claude**) | chat partout | « cet ordre » doit être compris ; ces deux écrans servent aux ouvrières | `docs/adr/0025-chat-et-mode-secours.md` |
| Retour au chat par un bouton, sans test automatique de l'agent en arrière-plan (**décidé par Claude**) | sonder l'API régulièrement | chaque sonde est un appel facturé | `docs/adr/0025-chat-et-mode-secours.md` |
| Ordre confirmé : avant, « Créer l'ordre » dans un formulaire ; après, phrase dans le chat, carte, confirmation. L'ordre et la fermeture de la carte sont dans la même transaction, la base tranche (`UPDATE … WHERE status = 'pending'`) : deux clics ne créent jamais deux ordres (**décidé par Claude**) | bouton désactivé seulement | le navigateur ne garantit rien | `src/atelier/chat/service.py` (`confirm_card`) |
| Une seule carte en attente ; une nouvelle carte remplace l'ancienne, une carte par réponse (**décidé par Claude**) | plusieurs cartes en attente | « plutôt 30 » corrige la carte au lieu d'en ajouter une | `src/atelier/chat/service.py` |
| Carte refusée à la confirmation : fermée avec sa raison ; boutique injoignable : la carte reste, à confirmer plus tard (**décidé par Claude**) | toujours fermer | une panne passagère ne fait pas tout redire | `src/atelier/web_chat.py` |
| Boucle d'outils propre au chat, en plus de celle du plan (**décidé par Claude**) | réutiliser `run_tool_loop` | la sortie est une phrase, pas un outil de fin, et la cause de la panne est gardée | `src/atelier/chat/agent.py` |
| 20 derniers messages envoyés au modèle, en texte, sans les appels d'outils passés ; 60 s par appel (**décidé par Claude**) | toute la conversation ; résumé | coût borné ; les outils relisent l'état réel à chaque message | `src/atelier/chat/service.py` (`HISTORY`) |
| Appel au modèle hors de la boucle asynchrone (`run_in_threadpool`) (**décidé par Claude**) | appel direct dans la route | un message ne bloque pas les pointages | `src/atelier/web_chat.py` |
| Formulaires « ordre » et « lancement » repliés, ouverts d'office en panne (**décidé par Claude**) | les cacher tant que l'agent répond | toujours à un clic, même si la panne n'est pas encore connue | `src/atelier/templates/orders.html` |
| Nom d'article qui contient un prénom d'ouvrière, et consignes des fiches : jamais donnés à l'agent (**décidé par Claude**) | tout envoyer | l'agent ne reçoit que des codes | `src/atelier/chat/tools.py` |
| Échéance passée refusée dans le chat (**décidé par Claude**, ADR 0025) | l'accepter comme le formulaire | le code vérifie la date d'une proposition | `src/atelier/chat/tools.py` |
| Eval du chat : vrais outils sur un atelier fictif en mémoire, quatre cas (**décidé par Claude**) | réponses d'outils écrites à la main | on note ce qui tourne vraiment | `tools/eval/workshop.py` |
| Imprévu : avant, formulaire, lecture, réponse, puis bouton « Demander un plan » ; après, conversation, une carte, et sa confirmation enregistre l'imprévu et demande le plan (**décidé par Claude**) | deux confirmations | un imprévu signalé sert à refaire le plan ; le plan reste à valider | `src/atelier/web_chat.py` (`confirm`) |
| Plan demandé après la réponse du chat, par la même fonction que l'écran Plan ; le code annonce le résultat (**décidé par Claude**) | le modèle du chat construit ou raconte le plan | une seule vérification et une seule trace ; un plan refusé n'atteint ni l'écran ni le modèle du chat | `src/atelier/chat/plans.py` |
| La carte montre le plan tant qu'il attend ; décidé sur l'écran Plan, elle le dit et n'a plus de bouton (**décidé par Claude**) | copier le plan dans la carte | une seule source : pas de vieux plan validé par erreur | `src/atelier/chat/service.py` (`_plan_of`) |
| Trois questions au plus pour un imprévu : limite donnée à l'agent, pas imposée par le code dans le chat (**décidé par Claude**) | compter les échanges | la propriétaire mène la conversation et peut s'arrêter | `src/atelier/chat/agent.py` |
| Écrans des imprévus : avant, l'attente de l'agent bloquait les pointages ; après, appel dans un autre fil (**décidé par Claude**) | laisser jusqu'à la fin de la démo | une ouvrière doit toujours pouvoir pointer | `src/atelier/web_incidents.py` |
| Règles : avant, écran d'édition prévu ; après, modifiées dans le dépôt, eval avant fusion | écran d'édition | décision de la propriétaire | `CLAUDE.md`, `SPEC.md` §7 |

## 12. Plan en colonnes (12 décembre 2026, ADR 0027, décidé par Claude)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Changer une affectation : avant, taper un numéro de carte et un rang ; après, un menu « Nouvelle place » sur la carte, rangé par ouvrière | glisser-déposer ; deux menus (ouvrière, rang) | marche au clavier et sans JavaScript ; une ouvrière et une place ne peuvent pas se contredire | `src/atelier/templates/_plan_columns.html` |
| Rang : avant, un rang déjà pris était refusé ; après, la carte s'insère et les suivantes se décalent | échanger deux cartes | « en premier » doit marcher en un geste ; le code vérifie toujours le plan entier | `src/atelier/planning/service.py` (`change_assignment`) |
| Le menu ne propose que des ouvrières présentes et compétentes, et rien avant une carte en cours | proposer tout, puis refuser | moins de refus ; le vérificateur tranche toujours | `src/atelier/planning/columns.py` |
| Changements signalés sur les cartes et les colonnes, plan à valider placé au-dessus du plan suivi | liste « carte : avant → après » | ce qui attend une décision se voit en premier | `src/atelier/templates/plan.html` |
| Champs affichés en liste blanche, protégés par un test : ni total, ni durée, ni charge par ouvrière | afficher la charge prévue | pas de comparaison entre ouvrières (ADR 0024) | `src/atelier/planning/columns.py` |

## 13. Retouche (12 décembre 2026, ADR 0029)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Pièce à retoucher : avant, bloquée ; après, une carte du plan, avec l'opération et le temps choisis par la propriétaire ; ordre « partiellement livré » dès le premier envoi s'il reste des pièces | carte créée toute seule | règles validées par la porteuse du projet le 12 décembre 2026 | `src/atelier/rework.py` |
| Résultat rangé par variante, pas sur la carte (**décidé par Claude**) | deux nombres sur la carte | avec le pointage, la carte dirait qui réussit ses retouches (ADR 0024) | `src/atelier/models.py` (`ReworkResult`) |
| Un seul nombre à écrire, les pièces bonnes ; les autres sont jetées (**décidé par Claude**) | deux cases | la somme est toujours juste | `src/atelier/templates/order.html` |
| Temps estimé pour toute la carte, hors de la médiane (**décidé par Claude**) | temps par pièce | une reprise n'est pas un lot normal et fausserait la médiane | `src/atelier/punching.py` (inchangé) |
| Opération choisie parmi celles de l'ordre (**décidé par Claude**) | toute la liste | on reprend un travail déjà prévu par la fiche | `src/atelier/rework.py` |
| « Retouche » écrit au pointage et sur le plan, pas au grand écran (**décidé par Claude**) | partout | l'écran vu par toutes ne montre que ce qui sert à travailler | `src/atelier/punch_view.py` |

## 14. Vue d'ensemble des blocages (12 décembre 2026, tâche 4.3, décidé par Claude)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Écran Blocages : avant, les blocages déclarés seulement ; après, aussi les opérations qu'aucune ouvrière présente ne sait faire | un second écran | tout ce qui est arrêté se lit au même endroit | `src/atelier/stoppages.py` |
| Cause « compétence » quand personne dans l'atelier ne connaît l'opération | tout appeler « absence » | attendre une arrivée ne servirait à rien : il faut compléter les compétences | `src/atelier/stoppages.py` |
| Personne de présent : une seule phrase | une ligne « absence » par opération | avant les arrivées du matin, tout serait en alerte | `src/atelier/templates/blockages.html` |
| Même photo et même règle de compétence que le plan | une requête à part | l'écran et le vérificateur ne peuvent pas se contredire | `src/atelier/stoppages.py` |

## 15. Mode démo (12 décembre 2026, ADR 0030, décidé par Claude)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Semaine jouée avec les fonctions de l'application | écrire dans les tables | la démo ne montre que des états possibles | `src/atelier/demo.py` |
| Générateur dans le paquet, pas dans `tools/demo/` comme prévu au plan | copier `tools/` dans l'image | l'image ne contient pas `tools/` | `src/atelier/demo.py`, `Dockerfile` |
| Plans de la semaine enregistrés comme faits à la main | les attribuer à l'agent | ne pas faire croire que l'agent les a faits | `src/atelier/demo.py` |
| Durées tirées au hasard par carte, jamais selon l'ouvrière | une vitesse par ouvrière | pas de rendement individuel (ADR 0024) | `src/atelier/demo.py` |
| Une seule horloge simulée pour les écrans, les lignes et le journal | simuler les écrans seulement | sinon un envoi de la démo serait daté d'aujourd'hui | `src/atelier/clock.py`, `src/atelier/models.py` |
| Base de démo à part et bandeau sur chaque écran | même base | ne pas confondre avec la base habituelle | `compose.demo.yaml`, `src/atelier/templates/base.html` |
| Photo du plan : la médiane est calculée une fois par opération au lieu d'une fois par carte, même résultat | ne rien changer | calcul répété inutile | `src/atelier/planning/service.py` |

## 16. Démarche guidée (12 décembre 2026, ADR 0031)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Quatre écrans qui servent aussi quand l'agent fonctionne | chat seul | plan validé par la porteuse du projet le 12 décembre 2026 | `src/atelier/web_day.py` |
| Avancement lu dans les données (**décidé par Claude**) | étape enregistrée | toujours juste, même après un passage par le chat ou le menu | `src/atelier/day.py` |
| Plan « fait » s'il tient encore d'après le vérificateur (**décidé par Claude**) | plan validé aujourd'hui | une arrivée, un départ ou un nouvel ordre le remet « à faire » | `src/atelier/day.py` (`plan_still_holds`) |
| Code d'opération calculé à partir du nom, code d'ouvrière proposé (**décidé par Claude**) | les faire saisir | la propriétaire n'a pas à inventer un code | `src/atelier/day.py` |
| Mêmes routes pour le plan, avec `?journee=1` (**décidé par Claude**) | routes copiées | une seule vérification | `src/atelier/web_plan.py` |
| Une seule PR au lieu des deux prévues (**décidé par Claude**) | équipe et commandes d'abord | une démarche à moitié faite renverrait au menu | |

## 17. Style violet (12 décembre 2026, ADR 0032)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Crème et terracotta → gris clair, blanc et violet | retoucher la terracotta | image fournie par la porteuse du projet | `static/atelier.css` |
| Texte de 18 → 16 px, sauf pointage et grand écran (**décidé par Claude**) | même taille partout | tailles de l'image, sans perdre la lecture de loin | `static/atelier.css` |
| Chat : hauteur fixe, champ puis bouton → hauteur qui suit la conversation, un seul bloc de saisie (**décidé par Claude**) | garder la hauteur fixe | grand vide au départ, signalé par la porteuse du projet | `templates/_chat.html`, `static/atelier.css` |
| Police du système → Roboto, servie depuis le dépôt | la charger depuis Google | image fournie par la porteuse du projet ; démo hors ligne | `static/roboto-5.3.1.woff2` |
| Adresse de la feuille de style liée au fichier (**décidé par Claude**) | vider le cache à la main | l'ancien style restait affiché après une mise à jour | `src/atelier/main.py` |

## 18. Menu sans « Imprévus » (12 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Entrée du menu retirée, page gardée | supprimer la page | décision de la porteuse du projet : le chat enregistre les imprévus ; la page sert aux questions de l'agent et aux pannes (ADR 0025) | `templates/_nav.html` |
| Lien vers la liste depuis Blocages (**décidé par Claude**) | aucun lien en temps normal | les imprévus passés restent consultables | `templates/blockages.html` |

## 19. Menu latéral (12 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Menu en haut → menu à gauche, rubriques « Commandes et articles », « Équipe », « Écrans de l'atelier » | garder une seule ligne de liens | demande et maquette validées par la porteuse du projet | `templates/_nav.html` |
| Blocages et imprévus sous une seule entrée « Soucis » | deux entrées | maquette validée ; la liste des imprévus s'ouvre depuis Blocages | `templates/_nav.html` |
| Sous 900 px, menu derrière un bouton, avec l'attribut HTML `popover` (**décidé par Claude**) | JavaScript | le navigateur gère l'ouverture, Échap et le clic à côté | `templates/base.html` |
| Chat à droite à partir de 1280 px au lieu de 1101, sinon sous la page (**décidé par Claude**) | trois colonnes dès 1101 px | la page serait trop étroite entre le menu et le chat | `static/atelier.css` |

## 20. Tableau « À faire » (12 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Trois colonnes rangées par le code : à décider, en cours, fait aujourd'hui | cartes déplacées à la main | maquette validée par la porteuse du projet ; l'état vient des ordres et des pointages | `src/atelier/todo.py` |
| Travail regroupé par ordre et opération (**décidé par Claude**) | une carte par lot | moins de cartes, et rien qui désigne une ouvrière (ADR 0024). **À remplacer** : la porteuse du projet veut voir les lots, rangés par commande (23 décembre 2026, tâche 4.8) | `src/atelier/todo.py` |
| Un lot en pause reste « en cours » (**décidé par Claude**) | quatrième colonne | il est commencé et pas fini | `src/atelier/todo.py` |
| Nombre de décisions dans le menu (**décidé par Claude**) | aucun rappel | visible depuis chaque écran | `templates/_nav.html` |

## 21. Page Envois (12 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Envois de tous les ordres sur une page, malgré la boutique suspendue | attendre la fin de la démo | accord de la porteuse du projet ; aucun nouvel échange avec la boutique | `templates/shipments.html` |
| Mêmes routes d'envoi, avec `?liste=1` pour revenir à la page (**décidé par Claude**) | routes copiées | une seule vérification, rejeu sans doublon inchangé | `src/atelier/web_orders.py` |
| Les 20 derniers envois reçus (**décidé par Claude**) | tout l'historique | page courte ; le reste est dans chaque ordre | `src/atelier/web_orders.py` |

## 19 bis. Clé de l'agent (13 décembre 2026, ADR 0033)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Clé lue seulement par le SDK dans l'environnement → variable du processus, sinon celle du compte Windows ; vide = sans agent, exprès | `.env` obligatoire | demande de la porteuse du projet : la clé existait mais n'arrivait pas | `src/atelier/config.py` |
| Script de démarrage Docker qui transmet la clé (**décidé par Claude**) | commande à recopier | Docker ne voit pas le compte Windows | `tools/docker/demarrer.ps1` |

## 22. Déroulé de la démo (13 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| La brodeuse (`C06`) pointe son arrivée avant le plan (**décidé par Claude**) | suivre l'ordre de la liste de la demande | l'arrivée change le plan : la démo montre pourquoi on replanifie | `docs/demo.md` |
| Ouvrières désignées par leur code dans le document (**décidé par Claude**) | prénoms affichés à l'écran | aucun nom de personne dans le dépôt, même fictif | `docs/demo.md` |
| Cartes du chat vérifiées avec le faux client des tests (**décidé par Claude**) | vrai modèle | aucun appel au modèle pour écrire de la documentation ; les phrases de l'agent ne sont pas recopiées | `docs/demo.md` |

## 23. Compétences par le chat (13 décembre 2026, tâche 3.6)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| La carte donne seulement ce qui change : opérations en plus, en moins, coupe (`null` : inchangée) (**décidé par Claude**) | liste complète des compétences, comme l'écran | un oubli de l'agent ne retire rien ; la carte montre exactement le changement | `src/atelier/chat/tools.py` |
| Carte refusée si elle ne change rien, à la proposition comme à la confirmation (**décidé par Claude**) | enregistrer quand même | les compétences ont pu changer à l'écran entre les deux | `src/atelier/chat/tools.py` |
| Outil de lecture `list_operations` (code et nom) (**décidé par Claude**) | codes lus dans les fiches | une opération hors fiche doit pouvoir s'apprendre | `src/atelier/chat/agent.py` |
| Pas de migration : `chat_card.kind` est un texte libre, la carte garde le code de l'ouvrière (**décidé par Claude**) | colonne `worker_id` | rien à relier après la confirmation, l'événement `worker.skills_set` trace déjà | `src/atelier/models.py` |
| Le plan suivi ne change pas tout seul après la carte (**décidé par Claude**) | demander un plan à la confirmation | même règle que l'écran des compétences ; la démarche guidée signale déjà qu'il faut replanifier | `src/atelier/templates/_chat.html` |
| Fiche : la carte donne toute la fiche, dans l'ordre ; consigne `null` = inchangée (**décidé par Claude**) | seulement les étapes changées | une fiche est une suite ordonnée : la remplacer en entier est plus clair ; la carte signale qu'elle remplace la fiche actuelle | `src/atelier/chat/tools.py` |
| Temps de la fiche en secondes par pièce, comme l'écran ; l'agent convertit les minutes (**décidé par Claude**) | minutes dans la carte | un seul format dans la base et à l'écran | `src/atelier/chat/agent.py` |
| Nom d'opération ou d'article et consigne refusés s'ils contiennent un prénom d'ouvrière (**décidé par Claude**) | mêmes règles que les formulaires, qui l'acceptent | ADR 0022 : l'agent n'écrit jamais de prénom | `src/atelier/chat/tools.py` |
| Coupe : la carte est essayée en entier puis annulée avant d'être montrée ; elle garde les lots proposés par le code (**décidé par Claude**) | contrôles recopiés | mêmes refus que l'écran de la coupe, et la propriétaire voit les lots exacts | `src/atelier/chat/tools.py` |
| Outil de lecture `list_cuts` (coupes des ordres en cours) (**décidé par Claude**) | coupes dans `list_cards` | `list_cards` ne montre que le travail à planifier | `src/atelier/chat/tools.py` |
| Envoi : la carte envoie toutes les pièces prêtes, comme le bouton de l'ordre ; l'envoi est enregistré, puis envoyé après l'enregistrement, et reste en attente si la boutique ne répond pas (**décidé par Claude**) | quantités choisies dans le chat | même règle que l'écran ; un rejeu réutilise l'identifiant | `src/atelier/web_chat.py`, `src/atelier/shipments.py` |

## 24. Plan à la main après la recette (13 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Après un refus, la page garde la saisie → avant : elle revenait au plan précédent (**décidé par Claude**) | — | recette : 32 lignes à refaire | `src/atelier/web_plan.py` |
| La liste d'une carte ne propose que les ouvrières présentes qui savent la faire (et celle déjà choisie) (**décidé par Claude**) | toutes les présentes | l'erreur « pas la compétence » ne peut plus arriver ; une carte sans personne le dit | `src/atelier/templates/plan_manual.html` |
| « Carte oubliée » dit qui sait la faire, sur cet écran seulement (**décidé par Claude**) | changer la vérification | la vérification et l'agent ne changent pas | `src/atelier/templates/_violations.html` |
| Panne de l'agent sur l'écran Plan : la cause du chat (`chat.outage.*`) dans l'adresse, au lieu de « L'agent ne répond pas » ; la trace garde `unavailable` (**décidé par Claude**) | une clé `plan.error.*` par cause | un seul jeu de messages pour le chat et le plan | `src/atelier/web_plan.py`, `src/atelier/planning/agent.py` |
| Grand écran : article, référence et carte sur une ligne ; deux colonnes au-delà de six présentes (**décidé par Claude**) | défilement automatique | un écran mural ne se lit pas en défilant ; 12 ouvrières au plus | `src/atelier/templates/board.html` |

## 25. Modèle `.env.example` (13 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| `BOUTIQUE_BASE_URL` et `BOUTIQUE_API_KEY` → `ATELIER_SHOP_URL` et `ATELIER_SHOP_API_KEY`, adresse vide par défaut (**décidé par Claude**) | garder les deux noms | le code ne lit que les seconds ; vide = boutique en mémoire, comme la démo | `.env.example` |
| Un test vérifie que chaque variable `ATELIER_*` lue par le code est dans le modèle (**décidé par Claude**) | liste tenue à la main | le modèle avait pris du retard sans que rien ne le voie | `tests/test_smoke.py` |
| `WEBHOOK_SECRETS` gardée, marquée « pas encore lue » (**décidé par Claude**) | la retirer | boutique suspendue, pas arrêtée | `.env.example` |

## 26. Surplus de coupe à l'envoi (13 décembre 2026, décision de la propriétaire)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Surplus = pièces prêtes au-delà de ce qui reste à envoyer de la commande, par variante ; avant : tout partait (**décidé par Claude**) | contrôle à la coupe | la décision porte sur l'envoi ; la coupe reste libre | `src/atelier/shipments.py` |
| Pièces gardées dans une table à part (`kept_piece`, migration 0012) (**décidé par Claude**) | une colonne sur l'ordre ; le journal | plusieurs envois partiels par ordre ; le journal n'est pas un état | `src/atelier/models.py` |
| Avec un surplus, deux boutons : « Envoyer la commande seule » ou « Tout envoyer » ; sans choix, refus (**décidé par Claude**) | un réglage par ordre | la propriétaire choisit au moment où elle voit les pièces | `src/atelier/templates/_ship_choice.html` |
| Dans le chat, le choix vient du bouton de la carte, jamais de l'agent ; brouillon et outil inchangés (**décidé par Claude**) | un champ dans `propose_shipment` | pas de changement de l'agent, donc pas d'eval | `src/atelier/chat/tools.py` |

## 27. Échéance passée dans le formulaire (13 décembre 2026, décision de la propriétaire)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Le formulaire « Nouvel ordre » refuse une échéance avant le jour de l'atelier, comme le chat ; le jour même est accepté (**décidé par Claude** pour le jour même) | refuser aussi aujourd'hui | même règle que le chat | `src/atelier/web_orders.py` |
| Après un refus, le formulaire garde l'article, la date et « urgent » ; avant : seules les lignes restaient (**décidé par Claude**) | — | la date refusée est celle qu'il faut corriger | `src/atelier/templates/orders.html` |
| L'écran des ordres reçoit l'horloge de l'application (**décidé par Claude**) | `date.today()` | tests à date fixe | `src/atelier/main.py` |

## 28. Annuler la dernière saisie de pièces abîmées (13 décembre 2026, décision de la propriétaire)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Une saisie annulée reste en base avec sa date d'annulation, et l'annulation va au journal ; avant : aucune correction possible (**décidé par Claude**) | effacer les lignes | rien ne s'efface, chaque décision reste rejouable | `src/atelier/quality.py` |
| Saisies numérotées par ordre (`defect.entry`, migration 0013 ; une ligne ancienne = une saisie) (**décidé par Claude**) | regrouper par heure | deux saisies dans la même seconde se mélangeraient | `src/atelier/models.py` |
| « La retouche a commencé » = ses pièces sont déjà sur une carte de retouche ; l'ordre doit être en production (**décidé par Claude**) | attendre le premier pointage | une carte déjà créée peut être dans un plan validé | `src/atelier/quality.py` |
| Seule la dernière saisie s'annule ; une carte de retouche ou un résultat mal saisis restent sans correction à l'écran (**décidé par Claude**) | tout rendre annulable | c'est ce que la décision couvre ; le reste touche aux plans | `docs/A-FAIRE.md` |

## 29. Effort de l'agent (13 décembre 2026, décision de la propriétaire)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Effort `medium` écrit dans le code (`AGENT_EFFORT`), compté dans l'empreinte des consignes ; avant : valeur par défaut du modèle (`high`) | `high` | choix de la propriétaire (coût) ; eval complète 59/60 (`docs/eval/2026-12-13-effort-medium.md`), le cas `imprevu-complet` relancé 3 fois : 3/3 | `src/atelier/planning/agent.py` |
| Consigne d'envoi du chat : la carte propose « commande seule » ou « tout », la propriétaire choisit (**décidé par Claude**) | — | suit la PR 83 | `src/atelier/chat/agent.py` |

## 30. Recette, points 5 et 7 à 10 (13 décembre 2026)
| Décision (avant → après) | Alternative écartée | Raison | Fichier |
|---|---|---|---|
| Plan de démo : trois raisons (bloquée avec sa cause, personne ne sait, attend l'étape d'avant) (**décidé par Claude**) | une seule phrase | la propriétaire sait quoi faire | `src/atelier/demo.py` |
| Temps saisis et affichés en minutes (deux décimales au plus, virgule), stockés en secondes ; l'agent reçoit toujours des secondes (**décidé par Claude**) | changer la base et l'outil de l'agent | aucune migration ni eval | `src/atelier/web_forms.py` |
| « Plan du jour » et « Soucis » : mêmes noms dans le menu, le titre et les liens ; le lien de panne « Imprévus » mène à Soucis (**décidé par Claude**) | — | Imprévus n'est plus dans le menu | `src/atelier/locales/fr.json` |
| Dates en jj/mm/aaaa ; « À rendre aujourd'hui » selon le jour de l'atelier (**décidé par Claude**) | couleur seule | lisible sans couleur | `src/atelier/web_orders.py` |
| Tablette de pointage sans lien vers l'accueil ; le grand écran le garde (**décidé par Claude**) | retirer partout | le grand écran est réglé par la propriétaire | `src/atelier/templates/_kiosk_header.html` |
| Site vitrine GitHub Pages en HTML et CSS écrits à la main, déployé par un workflow, sans dépendance ni compilation (**décidé par Claude**) | générateur de site statique | rien à installer ni à maintenir, aucun appel extérieur | `site/`, `.github/workflows/pages.yml` |
| Page `simulation.html` : chat simulé par un script inline à réponses écrites d'avance (mots-clés), sans modèle ni appel réseau, lisible sans JavaScript (**décidé par Claude**) | appeler le vrai modèle ; enregistrer une vidéo | site statique sans clé ni coût, invariants visibles (codes, l'agent propose, le code vérifie) | `site/simulation.html`, `site/style.css` |

## 31. Rôles : corrections de relecture de l'ADR 0034 (21 décembre 2026, **décidé par Claude**, à valider avec l'ADR)
- Haché au format `scrypt:n:r:p:sel:cle` (base64 url-safe), sans `$` : Docker Compose interprète `$` dans `.env`. Écarté : `$` doublé (`$$`) dans `.env`, piège pour la propriétaire.
- Grand écran : bouton vers `/connexion` au lieu de `/` ; pointage sans lien. Écarté : garder `/` (mène à une page refusée).
- Refus sans session : 303 vers `/connexion` avec message, GET comme POST ; htmx : 401 + `HX-Redirect`. Écarté : 401 nu pour les POST (page d'erreur brute dans un formulaire sans JavaScript).
- Origine comparée à `Host`, sans normalisation : `localhost` et `127.0.0.1` différents ; consigne d'ouvrir http://localhost:8000.
- 6.2 coupée en 6.2a (module, commandes, migration) et 6.2b (connexion, session, garde active) : PR plus petites.

## 32. Garde par défaut inactive jusqu'à la 6.2b (21 décembre 2026, **décidé par Claude**, tâche 6.1)
- Garde : dépendance globale `require_owner` passée à `FastAPI(dependencies=...)`, liste blanche dans `src/atelier/guards.py` ; interrupteur interne `GUARD_ACTIVE = False` (constante, pas de variable d'environnement) jusqu'à la tâche 6.2b. Écarté : une variable d'environnement (un réglage de plus à retirer ensuite).
- Le test vérifie la déclaration (chaque route hors liste blanche porte `require_owner`), pas le refus : le refus arrive avec la session (6.2b).
- `GET POST /connexion` sont dans la liste blanche (couples méthode, chemin) mais pas encore déclarés : tolérés par `PLANNED_PUBLIC_ROUTES`, que la 6.2b vide ; le test échoue si une autre route de la liste manque.
- Libellé `nav.back_home` remplacé par `nav.owner_login` (« Connexion de la propriétaire »). Le lien mène à une 404 jusqu'à la 6.2b.

## 33. Module `atelier.auth` (21 décembre 2026, **décidé par Claude**, tâche 6.2a)
- Un seul fichier `src/atelier/auth.py` (fonctions et commandes), lancé par `python -m atelier.auth`. Écarté : un paquet avec `__main__.py` (rien à y ranger de plus pour l'instant).
- Tables `owner_credential` (haché, une ligne remplacée à chaque redéfinition) et `owner_session` (`token_hash` SHA-256 unique, `created_at`, `expires_at`, `closed_at`), migration 0014. Écarté : garder l'historique des hachés (inutile, et un ancien haché reste attaquable).
- `verify_password` relit n, r, p dans le haché et renvoie faux pour tout haché mal formé, sans exception. Un `ATELIER_OWNER_PASSWORD_HASH` mal formé lève une erreur (clé de catalogue, sans la valeur) au lieu d'être ignoré : la 6.2b refusera de démarrer plutôt que retomber sur la base.
- La confirmation est comparée par `hmac.compare_digest` ; la longueur minimale (10) est vérifiée avant.
- Les tests de commande abaissent `SCRYPT_N` (2**4) pour la vitesse ; un test garde les paramètres réels du format.
- `owner_password_set` au journal : reporté à la 6.3 (plan de l'étape).

## 34. Connexion, session et garde active (21 décembre 2026, **décidé par Claude**, tâche 6.2b)
- Routes dans `src/atelier/web_auth.py`, gabarit `login.html` (mise en page « poste » : ni menu ni chat) ; garde dans `src/atelier/guards.py`, qui lit le mot de passe et la session à chaque requête. `GUARD_ACTIVE` et `PLANNED_PUBLIC_ROUTES` retirés.
- Refus par deux exceptions (`NoPasswordError`, `OwnerRequiredError`) traitées dans `main.py` : 503 en texte brut avec le message du catalogue ; 303 vers `/connexion?suite=…&motif=requise` (la page affiche « Connectez-vous pour continuer. » seulement avec `motif=requise`) ; htmx : 401 + `HX-Redirect` vers `/connexion?motif=requise` (sans `suite` : le chemin d'un appel htmx n'est pas celui de la page). `suite` garde la requête d'un GET, jamais d'un POST ; refusée (retour à `/`) si elle ne commence pas par un seul `/` ou contient `\`, retour à la ligne ou tabulation.
- Un `ATELIER_OWNER_PASSWORD_HASH` mal formé donne un 503 avec son message à chaque requête (sauf `/health`), au lieu d'empêcher le démarrage annoncé au §33 : même effet (jamais de retour silencieux à la base), et `/health` répond toujours.
- Le délai fixe de 2 secondes (prévu en 6.3 dans le plan) est fait ici, à la demande de la porteuse du projet : `login` est asynchrone : `await asyncio.sleep` pour le délai, contrôle scrypt et base via `run_in_threadpool`, donc un échec n'occupe aucun fil pendant 2 s ; `web_auth.sleep` remplacé par les tests (aucune attente réelle, sauf un test à délai réduit qui vérifie que `/health` reste rapide). Échec : 401, page de connexion avec message neutre, sans cookie.
- Cookie `atelier_session` : `HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age` de 12 heures ; l'expiration réelle est contrôlée en base (`expires_at`). Déconnexion : bouton dans le menu (formulaire POST), session close en base, cookie effacé. Pas d'attribut `Secure` : l'atelier est servi en HTTP sur le poste seul ; réglable avant un hébergement, voir ADR 0034 (mesures reportées).
- Tests : `tests/owner.py` (`login_owner` ouvre une session en base et pose le cookie ; `define_owner_password` seul pour le pointage et le grand écran), haché à coût réduit (n=16) pour la vitesse. La vraie connexion par formulaire est testée dans `tests/test_login.py`.
- Avant la 6.4, le mode démo exige aussi la connexion (aucun réglage pour la couper) : `test_demo_mode.py` passe par `login_owner`.

## 35. Contrôle d'origine et journal des connexions (21 décembre 2026, **décidé par Claude**, tâche 6.3)
- Contrôle fait au début de la garde globale `require_owner` (`src/atelier/guards.py`), avant le mot de passe et la session : un POST d'une autre origine reçoit 403 (texte du catalogue `auth.error.origin`), jamais une redirection vers la connexion. Couvre toutes les routes POST, `/connexion`, `/deconnexion` et `/pointage` compris, formulaires classiques comme htmx. Écarté : un middleware à part (deux endroits à garder en phase avec la liste des routes).
- Comparaison de `hote:port` de `Origin` avec l'en-tête `Host` reçu, en minuscules (un nom d'hôte ne dépend pas de la casse) ; schéma `http` ou `https` accepté sans comparaison : `request.url.scheme` peut être réécrit par proxy-headers d'uvicorn (`X-Forwarded-Proto`), et deux schémas ne servent pas le même `hote:port`. `X-Forwarded-Host` ignoré. `Referer` seulement si `Origin` est absent (un `Origin` valable prime sur un `Referer` étranger) ; un `Origin` étranger ou `null` est refusé sans repli sur `Referer`. `Origin`, `Referer` ou `Host` présent plusieurs fois : refus, motif `duplicate`. `localhost:8000` et `127.0.0.1:8000` sont deux origines différentes (`docs/installation.md`). Les GET ne sont pas contrôlés.
- Événements (`entity="owner"` ou `"owner_session"`, sans payload sensible) : `owner_login` et `owner_logout` (acteur `owner`, numéro de session), `owner_login_failed`, `access_denied` et `post_origin_refused` (acteur `anonymous`, payload méthode et chemin sans paramètres ; `reason` = `missing`, `duplicate` ou `mismatch` pour l'origine, jamais la valeur de l'en-tête), `owner_password_set` écrit par `set_owner_password` (commande comme tests). Nom `post_origin_refused` ajouté à la liste de l'ADR 0034 point 6, demandé par la tâche.
- Rien n'est écrit pour une requête publique acceptée (pointage, grand écran, connexion affichée, health). Journal limité : pour `access_denied` et `post_origin_refused`, au plus une ligne par minute et par (type, motif, méthode, famille de chemin = modèle de la route) ; la ligne suivante de la même clé porte `suppressed`, le nombre de refus non écrits. Compteur en mémoire (`RefusalLimiter`, horloge injectable, remis à zéro au redémarrage) ; écarté : un compteur en base (une écriture par refus, ce qu'on veut éviter).
- Tests : une fixture automatique de `tests/conftest.py` ajoute à chaque `TestClient` un `Origin` de son propre hôte (comme un navigateur) ; l'application n'a aucun réglage pour couper le contrôle. Les tests de refus retirent ou changent l'en-tête.

## 36. Mode démo et connexion (21 décembre 2026, **décidé par Claude**, tâche 6.4)
Remplacé par le §73 : ces réglages n'existent plus.
- `ATELIER_AUTH` lu dans `load_settings` (`src/atelier/config.py`) : vide ou `active` = garde active ; `desactivee` refusée sans `ATELIER_DEMO_NOW` ; toute autre valeur refusée, casse comprise (`ACTIVE`, `off`, `désactivée` avec accents). Refus par `SettingsError` avec un message du catalogue (`auth.error.auth_outside_demo`, `auth.error.auth_unknown`) : uvicorn n'arrive pas à créer l'application et s'arrête. Écarté : accepter des synonymes (un plan B doit être un réglage exact).
- Connexion désactivée : la garde `require_owner` laisse passer **après** le contrôle d'origine des POST, qui reste actif (protection contre un site extérieur même sans connexion) ; ni mot de passe exigé, ni session. Écarté : couper aussi le contrôle d'origine (rien à gagner pour la démo).
- Bandeau « Connexion désactivée (mode démo) … » dans `base.html`, sous le bandeau du mode démo, sur chaque écran (pointage, grand écran et connexion compris), `role="alert"`, en gras.
- `auth_disabled_start` écrit au démarrage dans `create_app` (acteur `system`), seulement si la table `event` existe : sur une base pas encore migrée, un avertissement dans la console suffit. Une ligne par création de l'application (un redémarrage en ajoute une).
- Mot de passe de démo dans Docker : `ATELIER_OWNER_PASSWORD_HASH` dans `.env` recommandé plutôt que `definir-mot-de-passe` dans le conteneur, car `docker volume rm atelier-demo` (remise à zéro de la semaine) efface aussi le mot de passe en base. Le haché n'a ni `$` ni espace : aucun échappement à faire dans `.env` (vérifié avec `docker compose config`).
- Test des ports étendu à `compose.demo.yaml` (paramétré, forme longue `host_ip` comprise) dans `tests/test_demo_locale.py` plutôt qu'un second test à part.

## 37. Refonte ergonomique des écrans (21 décembre 2026, **décidé par Claude**, demande de la porteuse du projet)
- Même style que l'ADR 0032 (couleurs, Roboto, cartes, pilules) : seule la mise en page change, donc pas de nouvel ADR. Aucune route, aucun texte du catalogue, aucun contrôle ne change ; les formulaires marchent toujours sans JavaScript.
- Plan du jour : « Replanifier » et « Faire le plan à la main » en haut de page ; blocages en bande courte sous le titre ; plan proposé avec « Valider » et « Refuser » dans une barre collée en bas de l'écran pendant la lecture ; cartes plus serrées (numéro de carte sur la ligne du lot, « En cours » en étiquette verte à côté du travail) ; colonnes plus étroites (trois à côté du chat en 1366 px) ; travail sans ouvrière sur toute la largeur ; règles repliées dans un `<details>`. Page de démo : 4 640 px de haut avant, 2 780 après.
- Accueil : « Préparer ma journée » montre les quatre étapes à côté du bouton ; le chat reste à l'écran pendant qu'on lit la colonne de droite (`position: sticky`).
- Bandeaux mode démo et connexion désactivée : une seule bande fine, même taille sur le pointage et le grand écran (le bandeau de connexion y prenait la taille d'un message d'erreur de poste). Le bandeau de connexion garde `role="alert"` et passe en rouge.
- Grand écran : « Atelier » à gauche, « Connexion de la propriétaire » à droite et plus petit (le bouton était l'élément le plus visible de l'écran des ouvrières).
- Tableaux : ligne survolée repérée, chiffres alignés. Règles CSS en double retirées.
- Téléphone (moins de 600 px) : tableaux plus serrés (texte 14 px, marges réduites, césure des mots longs) pour que la dernière colonne ne soit plus coupée ; étiquettes (« À rendre aujourd'hui ») d'un seul bloc. Écarté : transformer chaque ligne en carte (il faudrait toucher tous les gabarits de tableau).
- Écarté : changer de couleurs ou de police (choix validé le 12 décembre) ; suggestions cliquables dans le chat (chaque clic appellerait le modèle).

## 38. Retiré, voir §74 : rapport des écarts entre plan proposé et plan validé (21 décembre 2026, **décidé par Claude**, ADR 0035, demande de la porteuse du projet)
- Calcul dans `src/atelier/planning/learning.py`, à partir du journal seul (`plan.decision`, `plan.assignment_changed`, `plan.validated`, `plan.rejected`, `plan.invalidated`) : aucune table ni migration. Rendu Markdown et commande dans `tools/apprentissage/` (hors de l'image Docker, comme l'eval).
- Semaine du lundi au dimanche, heures du journal (UTC, ADR 0020) : une décision prise juste après minuit heure de Tunis peut tomber la veille. Écart jugé sans effet sur un rapport hebdomadaire.
- Un changement compte pour la carte que la propriétaire a déplacée (type comparé à l'état juste avant), pas pour les cartes décalées dans la file. Un changement sur un plan ensuite refusé reste compté : c'est quand même une correction.
- Motif : champ libre, 200 caractères, espaces superflus retirés. Refusé s'il contient un prénom (ADR 0022) **ou un code d'ouvrière** (mot entier, casse ignorée) : sans cela, les motifs pourraient décrire une personne. Écartée : une liste fermée de motifs, qui serait une règle métier à fixer par la propriétaire (ADR 0035).
- Plans à la main et plans du mode démo : hors du rapport (aucune décision de l'agent à comparer).

## 39. Retiré, voir §74 : proposition de règle par l'agent (21 décembre 2026, **décidé par Claude**, ADR 0036, demande de la porteuse du projet)
- Code dans `tools/apprentissage/proposal.py` (hors de l'image, comme l'eval) ; seuls les exemples anonymisés sont calculés dans `src/atelier/planning/learning.py`.
- Seuil de 3 changements avant tout appel (`--min-ecarts`), 3 exemples par type, motif d'abord : réglages de départ, à revoir avec de vrais écarts.
- Remplacement des codes en mots entiers (lettres et chiffres), dans la photo, les plans, les raisons et les alertes ; un code inconnu de la photo reçoit aussi un pseudonyme.
- Le texte complet des règles est demandé (pas une seule ligne) : l'agent peut reformuler ou déplacer une règle ; la différence est montrée dans `proposition.md`.
- Pas de contrôle par mots interdits (« rendement », « classement ») : la règle 4 actuelle dit déjà « la plus rapide » ; la consigne de l'agent, la relecture de la PR et l'eval s'en chargent.
- `--cas-en-plus` ajouté à l'eval plutôt qu'un dossier de cas en attente : le test qui compte les 28 cas reste vrai tant qu'une proposition n'est pas adoptée.

## 40. Retiré, voir §74 : boucle complète de l'apprentissage (21 décembre 2026, **décidé par Claude**, ADR 0037, demande de la porteuse du projet)
- Règles comparées aux espaces près ; version suivante créée à la première utilisation (`active_rules`), pas au démarrage.
- La commande `proposer` compare désormais au fichier du dépôt (source des règles), plus à la version en base, qui peut avoir du retard.
- `adopter` vérifie aussi `prompts_hash` : une consigne ou un outil changé après l'eval la rend périmée.
- Essai de bout en bout : réponse du modèle écrite par Claude (crédit épuisé), rejouée par `--reponse`, eval non lancée, adoption impossible (refus d'une eval simulée). Remplacé par la section 49.
- Différence des règles : dernière ligne des règles actuelles terminée par un saut de ligne (sinon le diff collait deux lignes).

## 41. Format du code d'ouvrière (21 décembre 2026, **décidé par Claude**)
- Format du code d'ouvrière : on garde lettres et chiffres seulement (2 à 16), sans tiret ; le message du champ donne le format et un exemple (`title` + `workers.code_format`) au lieu d'accepter les tirets (**décidé par Claude**, confirmé par la propriétaire le 22 décembre 2026). Fichiers : `src/atelier/templates/workers.html`, `src/atelier/templates/day_team.html`.

## 42. Planificateur en code (22 décembre 2026, **décidé par Claude**, ADR 0038, demande de la porteuse du projet)
- Affectation gloutonne : cartes par priorité, chacune à l'ouvrière compétente libre le plus tôt, attente de l'étape précédente comprise. Écarté : un solveur (dépendance, plan difficile à expliquer).
- `regles.txt` reconnu par phrases connues (numéro, accents, casse et ponctuation finale ignorés) ; ligne inconnue, en double ou manquante = `RulesError`. Seul l'ordre urgence / échéance a un effet.
- À priorité égale, la coupe passe avant les lots. Avant, elle passait même avant une commande urgente.
- Lot en pause d'une ouvrière absente : repris selon la priorité de son ordre, pas d'office en premier.
- Coupe : 2 minutes par pièce, valeur reprise de la démo, faute de temps dans la fiche ; à confirmer par la propriétaire.
- Alerte de délai calculée sans pause ni nuit, faute d'horaires connus : elle ne signale que les retards certains avec ce plan. Travail après la coupe compté (`CardView.next`), sans l'envoyer à l'agent.
- La semaine de démo utilise ce planificateur ; ses plans restent enregistrés comme faits à la main.

## 43. Replanifier sans agent (22 décembre 2026, **décidé par Claude**, ADR 0038)
- Même événement `plan.decision` que l'agent, avec `source: code` et l'acteur `code` : rejeu et rapport des écarts (ADR 0035) marchent sans changement. Nouvelle origine de plan `code`, sans migration (colonne texte).
- Une seule transaction : le calcul est immédiat, il n'y a plus d'appel à sortir de la transaction.
- Règles illisibles : aucun plan, et l'écran du plan liste ce qui est inconnu, en double ou manquant.
- Le plan lié à un imprévu en texte libre reste demandé à l'agent jusqu'à la tâche 7.5.

## 44. Commande urgente et présence par formulaire (22 décembre 2026, **décidé par Claude**, ADR 0023 et 0038)
- Présence en un clic : un vrai pointage à l'heure actuelle (arrivée, retour de sortie ou départ), avec les contrôles et les effets du pointage, noté comme correction de la propriétaire ; motif rempli par l'outil. Une heure passée reste sur l'écran des corrections, avec un motif écrit.
- « Rendre urgente » ou « Retirer l'urgence » sur toute commande non terminée, même lancée ; tracé (`order.urgency_changed`). Le plan validé ne bouge pas : « Replanifier » est proposé sur les mêmes écrans.
- Boutons placés dans la démarche guidée (équipe, commandes), avec un lien depuis l'écran du plan : pas de nouvel écran.
- Message d'erreur des temps d'opération corrigé : la saisie est en minutes, pas en secondes.

## 45. Lot de changements de l'agent (22 décembre 2026, **décidé par Claude**, ADR 0039)
- Un seul outil, `propose_changes`, avec une liste de changements typés (présence, urgence, commande, arrêt, reprise), plutôt qu'un outil par changement : une demande = un appel, un refus refuse tout.
- La simulation et la validation exécutent la même fonction ; la première annule sa transaction. La carte est périmée si le résultat (plan et effets) n'est plus celui affiché ; l'heure qui passe ne suffit pas.
- `find_skus` : le code compose les références couleur × taille à partir de celles de l'article (« …-COULEUR-TAILLE ») et les vérifie toutes auprès de la boutique. L'agent n'écrit aucune référence.
- L'agent ne prépare plus de carte « imprévu » : un fait se représente (présence, urgence, arrêt) ou se refuse clairement. L'écran Soucis garde les imprévus en texte libre, encore planifiés par l'agent ; les anciennes cartes restent lisibles.
- Les faits récents envoyés à l'agent couvrent toute la conversation transmise, pas seulement le dernier message : sinon une panne racontée plus haut reparaîtrait. Quinze au plus.
- La liste des cartes envoyée au chat ne contient plus le travail après la coupe, qui ne sert qu'au code.
- Travail du jour déjà choisi (§58) : une commande que le lot rend urgente passe en tête du choix, comme par formulaire, et l'effet est annoncé. L'annulation remet l'ancien choix, sauf si la propriétaire l'a refait depuis. Une commande ordinaire attend d'être choisie, et la carte le dit.
- Une commande annulée par « Tout annuler » disparaît de « À faire », de « Planifier » et de « Commande urgente » ; elle reste dans « Ordres », marquée « Annulé ».
- Eval : 31 cas. Un départ prévu plus tard ne donne plus de carte ; trois cas ajoutés (plusieurs changements, commande ambiguë, machine en panne).

## 46. Démo de la planification autonome (22 décembre 2026, **décidé par Claude**)
- Article « Pantalon large » ajouté à la semaine de démo, jamais commandé : l'atelier connaît une référence, la boutique simulée quinze. L'exemple de la propriétaire montre ainsi les références ajoutées.
- Déroulé revu : plan sans agent d'abord, puis la phrase à plusieurs changements ; l'ancienne étape « un ordre simple par le chat » est retirée. Un test garde les nombres annoncés à l'étape 5.

## 47. Session close après inactivité (22 décembre 2026, **décidé par Claude**, ADR 0040, demande de la porteuse du projet)
- La porteuse du projet a demandé une session plus courte que 12 heures ; les valeurs (15 minutes sans action, 8 heures au plus) sont un choix de Claude, constantes de `src/atelier/auth.py`.
- Sans migration : `expires_at` avance à chaque action, une écriture par minute au plus. Un GET htmx est un rechargement automatique et ne prolonge rien.
- Un POST refusé renvoie, après la connexion, à la page du formulaire (`Referer` du même hôte) : avec une session courte, l'ancienne adresse donnait souvent une erreur 405.
- Numéros 45 et 46 : réservés aux PR 112 et 113, encore ouvertes.

## 48. Retiré, voir §88 : simulation de planification en ligne (22 décembre 2026, **décidé par Claude**, demande de la porteuse du projet)
- Avant : site vitrine et chat simulé par réponses écrites d'avance (§30). Après : une seule page, sans connexion, où l'on change l'équipe, les commandes et les machines, puis « Replanifier », valider ou refuser.

## 49. Retiré, voir §74 : règles proposées lisibles par le planificateur (22 décembre 2026, **décidé par Claude**, ADR 0041, demande de la porteuse du projet)
- Critère `same_worker` codé mais pas en service : seule façon d'avoir une proposition acceptable. L'exemple « même ouvrière pour tout le lot » reprend l'essai simulé du 21 décembre.
- Échéance menacée : même calcul que l'alerte de délai (sans pause ni nuit), donc seulement les retards certains.
- « Correction retrouvée » : la carte va à la même ouvrière, ou le lot reste dans les mêmes mains si c'était l'effet de la correction (le lot entier peut aller à une autre). Pour une carte déplacée dans la file : même place.
- Changer la place d'un critère sans effet n'est pas une nouvelle règle.
- Démonstration : une correction simulée par matin au plus ; `docs/apprentissage/essai-simule/` remplacé par `docs/apprentissage/demo-simulee/` (l'ancienne règle n'est pas lisible par le planificateur).

## 50. Urgence en trois clics et lots terminés (22 décembre 2026, **décidé par Claude**, demande de la porteuse du projet)
- « Urgence » à l'accueil, puis la commande, puis « Valider ce plan ». Avant : 5 clics, sans confirmation, « Replanifier » en bas de page. Le lien « Commande urgente » de l'écran du plan mène au même endroit.
- Choisir la commande la note urgente tout de suite et prépare un plan par le code ; rien ne change dans l'atelier avant la validation. L'urgence reste notée même si aucun plan n'est possible (personne n'est arrivé).
- Seules les commandes lancées et non finies sont proposées ; un lien mène à l'écran Commandes pour les autres.
- Un lot fini depuis la validation reste dans le plan suivi, marqué « Terminé ». Écarté : le retirer, car le plan affiché ne serait plus celui qui a été validé.
- Deux écrans ouverts à la fois sur une base neuve créaient deux fois la même version des règles (erreur 500) : le second lit maintenant celle du premier.

## 51. Avancement de l'eval en direct (22 décembre 2026, **décidé par Claude**, demande de la porteuse du projet)
- `python -m tools.eval` affiche l'essai en cours, puis son résultat, sa durée et le coût cumulé. Avant : rien jusqu'au rapport final.
- Écrit sur la sortie d'erreur : la sortie standard ne contient toujours que le rapport. Notes, verdicts et fichiers inchangés.

## 52. Outil `propose_changes` sans schéma strict (22 décembre 2026, **décidé par Claude**)
- L'eval réelle s'arrêtait deux fois au premier cas de chat, avant toute réponse. Cause probable, pas confirmée (l'eval masquait l'erreur) : avec `strict`, l'API compile les schémas en grammaire, limite leur complexité et peut dépasser nos 60 secondes d'attente ; cet outil a cinq formes au choix et est le seul schéma complexe ajouté depuis la dernière eval réussie.
- Avant : schéma imposé par l'API. Après : schéma donné à l'agent, entrée validée par Pydantic comme avant ; une entrée illisible lui revient comme une erreur. Les autres outils restent stricts.
- Le rapport d'eval, le terminal et le journal du chat gardent l'erreur exacte de l'API, pas seulement « unavailable ».

## 53. Une commande demandée seule reste un brouillon (22 décembre 2026, **décidé par Claude**)
- Eval réelle complète du 22 décembre : 30 cas sur 31. `chat-ordre-complet` réussit seul et échoue dans la suite, avec les mêmes consignes. Cause probable : deux outils convenaient (`propose_order`, un brouillon ; `propose_changes`, une commande créée, lancée et planifiée) et la consigne ne disait pas lequel choisir.
- Comportement gardé, celui du script de démo (étape 3) : une commande demandée seule donne un brouillon. À lancer, à planifier ou avec un autre changement : un lot. La consigne le dit maintenant.
- Le cas est essayé trois fois au lieu d'une, avec deux expressions interdites (« a été créé », « est enregistré ») : un seul essai ne montrait pas l'hésitation. Un échec affiche aussi la carte reçue.

## 54. Documentation réorganisée (23 décembre 2026, **décidé par Claude**, demande de la porteuse du projet)
- Une seule liste de priorités, `docs/FEUILLE-DE-ROUTE.md`. Avant : quatre listes (`CLAUDE.md`, `SPEC.md` §8, `docs/planification.md`, `docs/A-FAIRE.md`) qui se contredisaient.
- `docs/A-FAIRE.md` ne garde que les actions et décisions de la porteuse du projet, et les écarts connus ; `docs/planification.md`, que les tâches ouvertes.
- Rien n'est supprimé : documents remplacés dans `docs/archive/`, ancienne numérotation comprise. Écarté : archiver les anciens rapports d'eval, car l'eval s'y compare.
- ADR 0026 à 0033, 0037 à 0041 passés à « Accepté » : leurs PR sont fusionnées. Seule la ligne de statut change.
- Numéros 45, 46 et 51 à 53 : réservés aux PR 112, 113 et 118, encore ouvertes.
- Le résumé ci-dessous dit encore « coût par appel non calculé » : l'eval le calcule depuis la PR 99. Ligne laissée telle quelle pour ne pas gêner la fusion de la PR 118.

## 55. Accueil et menu court (23 décembre 2026, **décidé par Claude**, ADR 0042, demande de la porteuse du projet)
- La question de l'accueil suit l'état de la journée : personne d'arrivé, plan à valider, aucun travail, travail à choisir, plan validé. Un seul bouton plein à la fois.
- « Commande urgente » reste à l'accueil, à côté de « Nouvelle commande » : absente de la maquette, mais demandée la veille (§50).
- L'équipe et l'avancement des commandes quittent l'accueil : ils sont dans le plan et dans « À faire ».
- Un message écrit à l'accueil s'ouvre sur l'écran « Assistant ». La consigne de l'agent ne change pas.
- Dessin d'un article choisi d'après les mots de son nom (veste, hoodie, pantalon, sinon un haut) ; il décore, le nom est toujours écrit.

## 56. « À faire » : les lots sous leur commande (23 décembre 2026, **décidé par Claude**, ADR 0042)
- Une ligne par commande, fermée au départ ; ouverte, elle montre ses lots, un point par étape (la coupe comprise) et l'état en toutes lettres. Aucune ouvrière nommée.
- Tant que la coupe n'est pas notée, la variante est une seule ligne « Coupe » : les lots n'existent pas encore.
- Seules les décisions se mettent à jour seules : rafraîchir la liste refermerait les commandes ouvertes.
- Les brouillons ne sont pas dans la liste : ils attendent une décision, au-dessus.

## 57. Nouvelle commande et lots, une question par écran (23 décembre 2026, **décidé par Claude**, ADR 0042)
- Article, puis pièces, puis date. Les réponses passent dans l'adresse : le bouton « Retour » les garde. Rien n'est enregistré avant « Lancer la commande », qui crée et lance d'un seul geste, avec les contrôles déjà en place.
- La date se choisit toujours : trois propositions (une, deux ou trois semaines) ou une autre ; aucune n'est cochée d'avance.
- Les variantes s'affichent par leur SKU : l'atelier ne connaît ni la taille ni la couleur autrement.
- Lots : 5, 10, 15 ou 20 pièces (et la taille du réglage), ou « Autres tailles ». L'aperçu vient du code du serveur, sans rien enregistrer. L'écart avec la commande est annoncé avant la création.
- Quantité coupée limitée à 10 000 à la saisie : au-delà, c'est une faute de frappe.
- L'ancien écran « article et commande » en tableau est remplacé ; « Un nouvel article » reste dans « Préparer ma journée ».

## 58. Travail choisi pour la journée (23 décembre 2026, **décidé par Claude**, ADR 0042)
- Le choix est une liste de lots pour un jour ; ajouter une commande ajoute ses lots. Une coupe choisie vaut pour les lots qu'elle donne. Sans choix, le plan prend tout, comme avant.
- L'ordre choisi passe avant les règles. Un travail déjà commencé, ou gardé par une ouvrière présente, reste dans le plan même s'il n'est pas choisi.
- Une commande qui devient urgente passe devant le choix du jour. Sans choix, les règles la mettent déjà en tête.
- L'agent ne reçoit ni le choix ni les cartes écartées ; le code les ajoute à son plan, marquées « en attente ». Sa consigne et ses outils ne changent pas, donc pas de nouvelle eval.
- Un lot bloqué ne s'ajoute pas : il reste à gauche avec sa cause.
- « Planifier » ouvre cet écran ; le plan suivi ou à valider est à un clic, en haut.
- Au doigt, pas de glisser : il gênerait le défilement. « Ajouter », la flèche et « Retirer » font la même chose.

## 59. Plan du jour (23 décembre 2026, **décidé par Claude**, ADR 0042)
- Un seul plan à l'écran : celui à valider s'il existe, sinon le plan suivi. L'autre, les règles et les actions rares sont sous « Autres actions ».
- Le même écran sert au menu et à « Préparer ma journée ».
- « Changer le plan » ouvre une copie du plan validé, qui reste suivi jusqu'à la validation de la copie. Un travail commencé y revient à celle qui l'a commencé.
- Remettre un lot sans ouvrière y remet aussi la suite du lot, sinon le vérificateur refuserait l'ordre des opérations.
- « Tout répartir » donne ce qui reste sans déplacer le reste, à celle qui sait faire et a le moins de travail. Cette comparaison reste dans le code et ne s'affiche jamais (ADR 0024).
- Pendant le glisser, seules les colonnes des ouvrières qui savent faire l'opération restent actives. Au clic, seules elles sont proposées. Le vérificateur tranche toujours.
- Un lot sans ouvrière est une seule carte, « Puis Finition », pas une carte par étape. Quatre cartes visibles par colonne, les autres repliées.
- Le motif du changement (ADR 0035) reste possible au clic, pas au glisser.

## 60. Assistant à droite (23 décembre 2026, **décidé par Claude**, ADR 0042)
- L'assistant est fermé au départ : la page garde toute la largeur. « Assistant », dans le menu, l'ouvre à droite sans quitter la page ni perdre une saisie.
- Il reste ouvert d'une page à l'autre sur ordinateur. Sur téléphone il couvre l'écran, donc il se referme au changement de page.
- Panneau natif du navigateur (attribut `popover`), sans bibliothèque. Sans JavaScript, le lien ouvre la page « Assistant ».

## 61. « Plus » et les ouvrières (23 décembre 2026, **décidé par Claude**, maquette validée par la porteuse du projet)
- « Plus » montre des tuiles qui disent déjà l'essentiel : présentes, soucis, envois en attente. « Préparer ma journée », la liste de toutes les commandes et les opérations restent en liens, en bas.
- Présence, savoir-faire et correction des pointages d'une ouvrière sont au même endroit. Le même écran sert à « Préparer ma journée ».
- La tuile s'appelle « Ouvrières », pas « L'équipe » comme dans la maquette : la consigne de l'agent cite ce nom, et la changer demande une nouvelle eval.
- « Revoir le plan » apparaît quand le plan ne tient plus. Il ouvre le plan sans ce qui n'est plus possible, au lieu de le refuser ou de tout refaire.

## 62. Machines (23 décembre 2026, règle choisie par la porteuse du projet, le reste **décidé par Claude**)
- L'arrêt est calculé à partir de l'état des machines, sans ouvrir de blocage (ADR 0043) : une seule vérité, et l'ancien comportement quand aucune machine n'est notée.
- « Retirer » cache la machine et garde son histoire au journal. Le nom peut resservir.
- Une machine sert à une seule opération, ou à la coupe.
- La démo a neuf machines ; pendant la semaine passée, les deux surjeteuses sont en panne deux heures.

## 63. Pas d'écran Soucis (24 décembre 2026, suppression décidée par la porteuse du projet, le reste **décidé par Claude**)
- Avant : un écran Soucis, une question par écran. Après : chaque souci a son formulaire là où il se voit (ADR 0045), et l'assistant prend le texte libre. Les écrans des imprévus partent avec lui.
- « Quelque chose manque ? », sous chaque commande d'« À faire » : la cause, puis les lots, tous cochés. Un blocage par lot : le modèle de l'ADR 0026 ne change pas.
- La cause se lit sur la commande sans l'ouvrir. « C'est réglé » lève tous les lots de cette cause.
- La vue d'ensemble des blocages (`stoppages.py`) est retirée : plus aucun écran ne s'en sert.

## 64. Articles et envois (23 décembre 2026, **décidé par Claude**, maquette validée par la porteuse du projet)
- Fiche : une ligne par étape, dans l'ordre, avec − et + pour les minutes ; le total est celui de la fiche enregistrée. Vider une ligne retire l'étape.
- Envois : le bouton dit combien de pièces partent. Les pièces abîmées se comptent sur la même ligne, « à retoucher » et « à jeter » séparés (la maquette n'avait qu'un nombre) : la suite n'est pas la même.
- Le bouton d'envoi disparaît pendant ce compte, comme sur la page de la commande : des pièces comptées mais pas notées seraient parties.

## 65. Grand écran et pointage (23 décembre 2026, **décidé par Claude**, maquette validée par la porteuse du projet)
- Grand écran : une carte par ouvrière, « Ensuite : … » en bas. Le numéro de carte n'y est plus : plus personne n'a à le taper.
- Pointage : pavé tactile avec les chiffres et les lettres des codes, six au plus ; au-delà, le clavier de la tablette. Le clavier marche toujours, et seul sans JavaScript.
- « Commencer un autre lot » montre les lots possibles au lieu de demander un numéro : ceux qu'elle sait faire, ou tous si aucun savoir-faire n'est noté. Un lot bloqué n'y est pas, sans dire pourquoi : la propriétaire clique d'abord sur « C'est réglé ».

## 66. Paramètres et mode démo (23 décembre 2026, deux bases choisies par la porteuse du projet, le reste **décidé par Claude**)
- Deux applications dans le même serveur, une par base (ADR 0044), plutôt qu'un filtre dans chaque requête.
- La démo garde la connexion de l'atelier réel : un seul mot de passe, et une remise à zéro ne l'efface pas.
- La démo commence toujours le vendredi 15 janvier 2027 à 9 h : la même semaine à chaque remise à zéro.
- Un atelier sans article ouvre sur « Votre atelier est vide » : ouvrières, machines, articles, dans cet ordre.

## 67. Compteur de l'assistant (24 décembre 2026, demandé par la porteuse du projet, le reste **décidé par Claude**)
- Sous la conversation : taille du contexte, tokens de la demande et du jour, outils appelés, avec leur nom technique à côté.
- En direct : l'écran relit les chiffres chaque seconde pendant la réponse ; ils changent après chaque appel au modèle, pas mot à mot. Écarté : un flux continu, pour le même effet visible.
- Le contexte est ce que le modèle a lu et écrit à son dernier appel, sur 1 000 000 de tokens, la fenêtre annoncée par Anthropic. La maquette disait 200 000 : chiffre inventé.
- Lu dans le journal après la réponse : rien de nouveau en base. Pas de coût en argent : les prix changent.
- « Paramètres » le masque ou l'affiche ; affiché au départ.

## 68. Retours après essai (24 décembre 2026, demandés par la porteuse du projet, le reste **décidé par Claude**)
- La démo lancée par Docker se quitte à l'écran (ADR 0046).
- L'accueil d'un atelier encore vide a la même image que la démo, avec un bouton « Commencer » qui mène à la première étape pas faite.
- « Plus » ne montre que ce qui n'est pas dans le menu : « Préparer ma journée » en sort (l'accueil y mène), « Toutes les commandes » passe en bas d'« À faire ».
- Écarts entre atelier réel et démo, écran par écran : même menu, mêmes écrans. Trois écarts, corrigés : le retour à l'atelier, l'image de l'accueil, et les travaux (la démo en avait, un atelier neuf aucun).
- Travaux courants proposés partout (ouvrières, machines, articles) : assemblage, surjet, broderie, finition. Enregistrés seulement quand ils servent. Écarté : les écrire d'avance dans la base, qui ne serait plus vide.
- Nouvel article : son nom, puis les minutes par travail, à zéro pour ce qui ne sert pas. L'ordre est celui de la liste ; la fiche permet ensuite de le changer.

## 69. Personne n'attend tant qu'un travail est prêt (24 décembre 2026, correction demandée par la porteuse du projet, le détail **décidé par Claude**, ADR 0047)
- Le planificateur place d'abord la carte qui peut commencer le plus tôt, puis la plus prioritaire. Avant, une ouvrière libre pouvait attendre des heures une étape urgente pas encore prête.
- À début égal, la moins occupée, comme l'écrit la règle. Préférer celle qui vient de finir l'étape d'avant allait un peu plus vite, mais activait en douce la règle « même ouvrière ».
- La semaine passée de la démo garde l'ancienne règle, figée dans `demo_plan.py` : la démo ne bouge pas quand le planificateur s'améliore.

## 70. PostgreSQL et une seule base (24 décembre 2026, demandés par la porteuse du projet, le reste **décidé par Claude**)
- PostgreSQL 17 dans `compose.yaml`, volume `atelier-postgres` (ADR 0048). Remplace le §1 (« SQLite par défaut ») et les lignes sur SQLite pour l'installation Docker.
- Une seule base ; les données de départ sont écrites au démarrage si elle est vide (ADR 0049). Remplace le §66.
- Les données de départ s'arrêtent la veille au soir, quelle que soit l'heure du remplissage : la propriétaire commence sa journée elle-même.
- Un essai de l'assistant rend les numéros qu'il a pris (`atelier.db.trial`). Écarté : comparer les lots sans leurs numéros, car les numéros auraient continué à sauter à l'écran.
- La boutique factice connaît le pantalon large : la phrase de la démo passe maintenant par elle.
- Références acceptées sans boutique : celles des données de départ, avec ou sans date simulée.
- Texte trop long ou nombre trop grand envoyé hors formulaire : refus 422, au lieu d'une erreur 500 de PostgreSQL.
- « Paramètres » appelle ce réglage « Mode démo », avec « Activer » et « Désactiver » : ce sont les mots de la porteuse du projet.
- Port de la base pour pgAdmin ou DBeaver (demandé par la porteuse du projet) : 5433 et non 5432, souvent pris par un PostgreSQL installé sous Windows. Ouvert sur le poste seul.
- Plan B gardé sur SQLite, avec sa base à part : il doit marcher si PostgreSQL ne démarre pas. (Supprimé, §73.)
- Tests : SQLite par défaut, PostgreSQL avec `ATELIER_TEST_DATABASE_URL`. La CI fait les deux.

## 71. Refuser un plan (24 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0050)
- Avant : refuser puis redemander un plan redonnait le même. Après : « Qu'est-ce qui ne va pas ? », puis un autre plan, ou la raison pour laquelle il ne peut pas changer.
- Trois réponses seulement, celles que le planificateur sait suivre ; pour le reste, on donne le travail soi-même sur le plan.
- « Refuser ce plan » sort des « Autres actions » et passe à côté de « Valider ce plan » : ce sont les deux réponses possibles.
- Rien de nouveau en base : la demande est au journal, avec la décision.

## 72. Premier mot de passe à l'écran (24 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0051)
- Les deux champs sont sur le même écran : c'est une seule question, et l'erreur « différents » se corrige sur place.
- Création réservée à `localhost` sur le poste. Écarté : un code d'installation dans `.env`, qui remettrait une étape technique ; à reprendre avant un hébergement.
- Le pointage et le grand écran y mènent aussi tant que le mot de passe n'existe pas ; aucune commande n'est affichée à l'écran.
- Double clic : le second envoi connecte, au lieu d'afficher une erreur.
- La règle « 10 caractères au moins » ne change pas.

## 73. Une seule version, sans plan B (24 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0052)
- Avant : un second lancement sans connexion, à date fixée, sur SQLite. Après : un seul atelier, celui de la démo.
- `ATELIER_DEMO_NOW` part avec le plan B : il ne servait plus qu'à lui.
- Une ancienne ligne `ATELIER_AUTH` ou `ATELIER_DEMO_NOW` dans `.env` est ignorée. Écarté : refuser de démarrer, car la connexion reste active de toute façon.
- SQLite gardé pour les tests, les outils en mémoire et l'essai sans Docker, qui demande lui aussi le mot de passe.

## 74. Retrait de l'auto-apprentissage (24 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0053)
- Retirés : `planning/learning.py`, `tools/apprentissage/`, `docs/apprentissage/`, leurs tests, l'option `--cas-en-plus` de l'eval, le champ « Dire pourquoi » du plan et la règle facultative « même ouvrière ».
- « Un lot change trop de mains » (§71) reste : même calcul, demandé par le refus au lieu d'une règle.
- Versions de règles gardées en base : une décision passée dit quelles règles elle suivait. Écarté : une migration qui supprimerait la table.
- Motifs déjà notés au journal : laissés, le journal est en ajout seul.
- ADR remplacés gardés, avec leur statut changé seulement.

## 75. PostgreSQL seul, et une application sans logique de démo (24 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0054)
- Avant : deux moteurs, et une commande lancée hors de Docker écrivait dans un fichier à part. Après : un seul moteur, et la base de Docker par défaut. Remplace le §1 et la ligne « Tests » du §70.
- Commande de reprise d'une ancienne base SQLite retirée : elle ne servait qu'à des données fictives, et gardait SQLite dans le code.
- Eval : base jetable, effacée à la fin (`tools/scratch_database.py`). Écarté : la base de l'atelier, qu'un outil ne doit jamais toucher.
- Pendant les tests, `DATABASE_URL` désigne le serveur de tests : un test ne peut pas ouvrir la base de l'atelier.
- `atelier.demo` devient `atelier.starting_data` et `ATELIER_DEMO_SKUS` devient `ATELIER_SHOP_SKUS` : ce sont des données de départ, pas une démo. Une ancienne ligne `ATELIER_DEMO_SKUS` est ignorée.
- `docs/demo.md` reste : c'est le texte de la présentation, pas du code.

## 76. Comparer l'ancienne et la nouvelle démarche (24 décembre 2026, **décidé par Claude**)
- L'ancienne démarche est rejouée avec son vrai code (commit `7a0f3e5`), pas une imitation : la même journée tourne sur les deux versions, chacune dans son processus.
- La semaine passée suit le même plan simple dans les deux cas : sinon les deux matins diffèrent (33 cartes ouvertes contre 17).
- Un numéro ajouté à la consigne fait expirer le cache selon l'heure simulée. Sans lui, une journée rejouée en quelques minutes paraîtrait moins chère qu'une vraie.
- Dépense plafonnée à 3 $ par défaut ; le relevé est écrit après chaque événement.
- Planification seule (`tools.comparaison.plans`) : 9 cas de l'eval et 4 moments de l'atelier entier, donnés à l'identique à l'agent et au code. Les petits cas seuls ne départagent pas : l'agent les réussissait déjà tous dans les evals payées.
- Résultats gardés : `docs/eval/comparaison-2026-12-24-1141.md` (avant l'ADR 0047) et `…-1222.md` (trois essais, après).
- Outil gardé après le passage à PostgreSQL seul : la nouvelle version tourne sur une base jetable. L'ancienne garde sa base d'alors, dans son dossier temporaire ; rien de cela n'entre dans l'application.

## 77. Refuser un plan en le disant à l'assistant (24 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0055)
- Avant : la consigne citait l'écran Soucis, supprimé, et un refus se disait seulement à l'écran. Après : la consigne ne cite que des écrans qui existent, et « pas trop pour B2 » donne un autre plan.
- Le refus part sans carte de confirmation, comme le clic de l'écran ; le nouveau plan, lui, se valide.
- La phrase sur la demande suivie emploie les codes, pas les prénoms : elle est renvoyée à l'agent avec la conversation.
- Un plan redemandé et identique au plan refusé est annoncé aussi dans la conversation.
- Eval : 35 cas. L'atelier fictif sait montrer un plan qui attend (`waiting_plan`).
- Écarté : refuser par l'assistant un plan où elle a déplacé des travaux, ils seraient perdus sans avertissement.

## 79. Ouvrière placée sur une machine (25 décembre 2026, règles de la porteuse du projet, le reste **décidé par Claude**, ADR 0056)
- Avant : une panne arrêtait un travail, le lot restait à son ouvrière. Après : elle est « Sans tâche » et ses lots retournent à « À faire ».
- Une ouvrière placée mais absente ne réserve pas le travail : sinon son absence l'arrêterait pour toutes.
- La suite d'un lot retiré sort aussi du plan, même chez une autre ouvrière : elle ne peut pas être faite avant.
- Le lot en cours est arrêté par un pointage, pas effacé : la durée garde le temps des deux ouvrières. Une fausse panne se rattrape en annulant ce pointage.
- « Sans tâche » est calculé, et s'affiche aussi pour celle qui a fini tout son travail.
- Une seule règle, `Duties`, sert au planificateur, au vérificateur et aux écrans.
- Un travail que d'autres savent faire mais dont la machine est prise attend, avec sa raison : « Attend une machine ».
- Assistant : deux changements de plus dans le lot existant (`machine`, `placement`) et une lecture (`list_machines`), au lieu d'un outil d'écriture. Une panne dite seule garde le plan, sans rien redonner ; « et refais le plan » le refait (`replan`). Un placement refait le plan.
- Si une phrase dit une panne et un placement, la panne passe d'abord, quel que soit l'ordre des mots.
- Atelier sans machine notée : une panne reste un arrêt de l'opération, comme avant.
- Eval : 38 cas, dont trois avec des machines.
- Une machine réparée revient sans ouvrière. Retirer une machine libère l'ouvrière sans toucher à ses lots.

## 80. L'assistant relie chaque machine à son travail (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : `list_machines` donnait seulement un code (« ASSEMB »). Après : le nom du travail (« Assemblage ») et les codes des ouvrières qui savent le faire, lus en base.
- La consigne donne le vocabulaire du métier (piqueuse : assemblage, surjeteuse : surjet, brodeuse : broderie, tables de coupe et de finition). La liste de l'atelier prime.
- Écarté : une table de correspondance de plus en base, car chaque machine porte déjà son opération.
- Fusionné avant l'eval réelle, à la demande de la porteuse du projet : l'eval prévue pour les tâches 8.14 et 8.21 couvre aussi cette consigne.

## 81. L'atelier d'essai sur internet (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0057)
- Render et Neon, offres gratuites. Écarté : la base gratuite de Render, effacée après 30 jours.
- Un seul réglage, `ATELIER_HOSTED=oui`, ajoute les protections ; il n'en retire aucune. Une autre valeur arrête le démarrage.
- Pointage et grand écran derrière la connexion sur internet. Écarté : les laisser publics, car le code « C01 » se devine et les prénoms seraient visibles de tous.
- Dix connexions ratées en 15 minutes ferment la connexion pour tout le monde. Écarté : compter par adresse, car l'adresse du visiteur vient d'un en-tête qui se falsifie.
- Mesuré dans Docker avec la puissance de l'offre gratuite (0,1 processeur, 512 Mo) : 8 minutes au premier démarrage, 1 min 40 au réveil, 133 Mo de mémoire.
- La commande de démarrage est un script de l'image (`start.sh`) : Render ne lit pas les guillemets d'une commande composée, premier déploiement refusé (« not found »).
- Corrigé au passage : l'atelier vide affichait le titre de l'écran du mot de passe (deux textes avaient le même nom dans `fr.json`).

## Écarts à traiter (résumé)
aucun vérificateur de types · dépendances non verrouillées · authentification allégée (étape 6 bis avant hébergement) · coût par appel non calculé. Suivi dans `docs/A-FAIRE.md`.

## 78. Couleur et taille dans une liste, message juste, mots simples (24 décembre 2026, demandés par la porteuse du projet, le détail **décidé par Claude**)
- Le contrat de la boutique ne donne pas la liste de ses références (ADR 0018). L'atelier déduit donc la référence de celles que l'article a déjà (« …-COULEUR-TAILLE »), et la boutique la vérifie toujours. Un choix absent de la boutique est refusé avec une phrase claire.
- Un article tout neuf demande une référence de la boutique, une seule fois ; ensuite, tout se choisit. Écarté : demander à la boutique une route qui liste ses références, car elle est suspendue jusqu'à la démo.
- Les couleurs proposées sont courantes, plus celles de l'atelier ; « Une autre couleur » et « Une autre taille » restent possibles. À comparer aux vrais codes couleur de la boutique.
- « Préparer une commande sans la lancer » (écran Commandes) ne propose que les couleurs et tailles déjà fabriquées ; une nouvelle passe par « Nouvelle commande », qui lance la commande.
- « La journée est prête » s'affiche seulement s'il ne reste ni travail sans ouvrière ni décision. Sinon, l'écran dit ce qui reste.
- À l'écran, « ordre » devient « commande » et « SKU » devient « couleur et taille ». Les messages que l'assistant lit aussi (refus d'une proposition, effets d'un changement, alerte de délai) ne changent pas : les modifier demanderait une eval réelle.

## 79. Textes relus sans redémarrer (25 décembre 2026, **décidé par Claude**)
- Le catalogue `fr.json` est relu dès que sa date de modification change, comme les gabarits. Avant, `uvicorn --reload`, qui ne surveille que les `.py`, gardait les anciens textes : un écran qui utilisait un nouveau texte renvoyait une erreur 500 jusqu'au redémarrage. Coût mesuré : environ 0,02 ms par texte.
- Écarté : `--reload-include "*.json"`, qui demande la dépendance `watchfiles` et que chacun pense à l'option.

## 80. Écran Assistant : compteur à droite (25 décembre 2026, **décidé par Claude**)
- La conversation au milieu, le compteur et les 10 dernières demandes (heure, tokens lus et écrits, nombre d'outils) dans une colonne à droite, seulement si le compteur est affiché. Sur les autres écrans, le compteur reste sous la conversation. Sous 1 100 px, la colonne passe sous la conversation.
- Le menu mène à cet écran ; le panneau de droite s'ouvre par un bouton rond en bas à droite de chaque écran, avec « Agrandir » vers l'écran Assistant (demandé par la porteuse du projet). Remplace l'ouverture du panneau par le menu.
- Le bouton rond ne cache aucun bouton : au-dessus du menu sur téléphone, et une place libre à droite des barres du bas.

## 81. Zone de saisie de l'assistant (25 décembre 2026)
- Entrée envoie, le bouton devient une flèche, la phrase « N'écrivez aucun nom de personne… » disparaît de l'assistant (demandé par la porteuse du projet). Les protections du code ne changent pas.
- Maj+Entrée va à la ligne ; la flèche garde le libellé « Envoyer » pour un lecteur d'écran et au survol ; la phrase reste sur l'écran des corrections (**décidé par Claude**).
- Écran Assistant : conversation élargie (75 rem au lieu de 48) et texte plus petit (14 px au lieu de 16), demandé par la porteuse du projet ; tailles exactes, compteur réduit à 19 rem et panneau de droite inchangé (**décidé par Claude**). Sur téléphone, le champ de saisie reste à 16 px, sinon l'écran zoome.

## 82. L'assistant écrit au fil de l'eau (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : la réponse arrivait en un bloc à la fin. Après : le message envoyé s'affiche tout de suite, puis le texte à mesure que le modèle l'écrit, sur l'écran Assistant et dans le panneau.
- Le texte en direct est seulement montré. La réponse enregistrée, sa carte et les contrôles du code arrivent à la fin, comme avant ; sans JavaScript, la page marche comme avant.
- Transport : événements envoyés par le serveur (`GET /assistant/direct`), lus par `EventSource`, sans dépendance nouvelle. Écarté : WebSocket, inutile dans un seul sens ; l'extension SSE de htmx, une dépendance de plus.
- Une coupure au milieu de la réponse efface le texte commencé, garde le message et donne la cause, avec « Réessayer ». Le SDK ne relance pas seul un appel déjà commencé.
- Le délai de 60 secondes compte maintenant le silence du modèle, pas toute la réponse.
- Pas d'eval réelle à refaire pour ce changement : consigne, outils et réglages envoyés au modèle sont les mêmes.

## 83. Historique de l'assistant : outils cliquables (25 décembre 2026, demandé par la porteuse du projet)
- Une demande qui a appelé des outils s'ouvre sur leur liste ; chaque outil s'ouvre sur ce qui a été demandé et ce qui a été répondu, avec « refusé » si le code a dit non. Une demande sans outil ne s'ouvre pas et n'a pas l'air cliquable.
- Tout vient de la transcription déjà gardée au journal : ni migration, ni nouvelle donnée, et les anciennes demandes s'ouvrent aussi (**décidé par Claude**).

## 84. Menu complet, sans « Plus » (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0058)
- Avant : cinq entrées et une page `/plus`. Après : tous les écrans dans le menu, le travail du jour d'abord, puis « Mon atelier », « Écrans pour l'atelier », et les réglages en bas.
- Sur téléphone, un bouton « Menu » en haut remplace la barre du bas, où treize entrées ne tiennent pas.
- « Envois » et « Machines » gardent un nombre dans le menu, à la place des phrases des tuiles.

## 85. Écran Assistant : toute la hauteur (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- La carte de la conversation prend toute la hauteur et la largeur libres (remplace les 75 rem du § 81) ; la conversation défile dedans, la zone de saisie reste collée en bas de l'écran.
- Le compteur défile à part, à droite. Sous 1 100 px et sur téléphone, il passe sous la carte.

## 86. Tests plus rapides sur GitHub (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0059)
- Avant : tous les tests l'un après l'autre à chaque PR, environ 11 minutes, même pour un guide. Après : une PR qui ne touche que la documentation ou l'hébergement ne lance que les tests qui lisent ces fichiers ; une PR de code lance tout, en parallèle.
- Un fichier que la liste ne connaît pas compte comme du code. Sur `master`, tout passe toujours, car c'est cette version qui part en ligne.

## 87. « Ajouter une étape » : une ligne par clic (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : le bouton ouvrait cinq lignes vides d'un coup. Après : chaque clic pose une seule ligne à la suite des étapes, sans limite. Une ligne laissée sur « Aucune étape » n'est pas enregistrée, comme avant.
- Sans JavaScript, les cinq lignes s'ouvrent encore ensemble (ADR 0027). Le premier formulaire d'un nouvel article n'a pas ce défaut : une ligne par travail, et une seule pour « Un autre travail ».

## 88. Plus de page GitHub Pages (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : une simulation publique avec une copie en JavaScript du planificateur (§48). Après : plus rien à cette adresse ; pour essayer sans être devant le poste, l'atelier d'essai sur internet (ADR 0057).
- Retirés avec elle : la publication, l'outil qui fabriquait ses données et le test qui comparait les deux planificateurs. Un changement du planificateur ne se fait plus qu'à un seul endroit.
- Ce qu'on perd : un essai sans connexion. L'atelier en ligne demande le mot de passe de la propriétaire.

## 89. Le plan partage les machines (25 décembre 2026, règle de la porteuse du projet, le détail **décidé par Claude**, ADR 0060)
- Avant : une ouvrière placée sur une machine y restait et ne recevait que ce travail. Après : c'est son habitude ; le plan part de là et donne la machine à une autre s'il le faut.
- « S'il le faut » : quelqu'un reste sans travail parce que les machines sont prises, et le plan devient meilleur en changeant (moins de cartes sans ouvrière, moins de retards, lots finis plus tôt).
- Une machine ne va qu'à une ouvrière dans tout le plan, sans tour de rôle dans la journée : le plus simple à lire et à vérifier.
- Machine du jour : sous le nom de chaque ouvrière dans le plan, et « Changer une machine pour aujourd'hui » sous le plan à valider. Avec un nouveau plan, on repart des habitudes.
- Une panne ne retire que les cartes de cette machine ; une machine réparée retrouve son ouvrière habituelle.
- Données de départ : les machines sont notées la veille au soir, pour garder la semaine passée telle quelle.

## 90. Temps prévu par ouvrière (25 décembre 2026, choix de la porteuse du projet, le détail **décidé par Claude**, ADR 0061)
- Avant : le calcul additionnait les temps sans les montrer. Après : temps estimé sur chaque lot, total sous le nom de l'ouvrière, « Plus d'une journée » au-delà de 7 h 30.
- Le dépassement est signalé, pas refusé : le plan couvre souvent plusieurs jours.

## 91. Prénoms à la place des codes (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0062)
- Avant : l'assistant ne connaissait que des codes, et un message avec un prénom était refusé. Après : prénoms partout, plus aucun refus. Remplace les lignes plus haut sur les prénoms cachés ou refusés (messages, motifs, noms d'article, d'opération et de machine, demandes d'un refus de plan) et les codes dans `docs/demo.md`.
- Le modèle ne voit jamais le code : l'application traduit le prénom avant de contrôler. Écarté : lui donner les deux, il recopierait parfois le code.
- Même prénom : refusé à la création, avec le conseil d'ajouter une initiale. Écarté : afficher le code à côté, puisqu'on veut ne plus le voir.
- Le code reste dans « Ouvrières » sous « Code pour pointer » : sans lui, une ouvrière qui l'a oublié ne pointerait plus.
- Les anciennes consignes de plan et d'imprévu, que l'écran n'appelle plus, reçoivent encore l'identifiant de la photo ; seule l'interdiction d'écrire un nom y est retirée.
- Eval : un cas de plus, un prénom inconnu.

## 92. Coût estimé de l'assistant (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : le compteur montrait seulement des tokens. Après : aussi le coût estimé en dollars, pour la dernière demande, depuis ce matin et pour chaque demande de l'historique. « Mode démo » le masque avec le reste.
- Calcul : tokens lus, écrits, relus en cache et écrits en cache, chacun à son prix, selon le modèle noté au journal. Les anciennes demandes ont donc aussi leur coût.
- Tarifs publics d'Anthropic, avec la date du relevé, dans `src/atelier/pricing.py` seulement ; l'eval et les comparaisons lisent le même fichier. Si un tarif change, les anciennes demandes sont recalculées au nouveau prix.
- Tarif absent : « tarif du modèle inconnu », jamais 0 ; le total du jour le dit aussi, plutôt que d'afficher un total trop bas.
- « Estimé » : la facture fait foi. Un appel coupé en route n'est pas compté, car ses tokens ne sont jamais reçus.

## 93. Eval réelle « machines » acceptée (25 décembre 2026, lancée par la porteuse du projet)
- Verdict : accepté sur les 39 cas, donc tous les essais réussis. Modèle `claude-sonnet-5-5`, consignes `785b1cf0d087`, cas `cb12efe99d20` : les empreintes de `master` après la PR 175.
- Couvre en une fois le refus d'un plan en texte libre (8.14), les machines (8.21), leur partage par le plan (8.24) et les prénoms (8.26).
- Tokens : 528 en entrée hors cache, 1 111 117 lus dans le cache, 36 157 écrits dans le cache, 21 885 en sortie. Coût : environ 0,421 $, contre 2,514 $ sans cache (83 % d'économie).
- Rapport complet : `docs/eval/machines.md`. Prochaine eval à comparer à `docs/eval/machines.json`.
- ADR 0055, 0056, 0058, 0060, 0061 et 0062 passés à « Accepté » : leurs PR sont fusionnées.

## 94. Fournisseurs isolés et relais gratuit (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0063)
- Avant : la boucle de l'agent appelait le SDK d'Anthropic, et l'assistant s'arrêtait avec lui. Après : elle parle à un contrat, et une API gratuite prend le relais si sa clé est donnée.
- Un seul adaptateur pour tous les secours : ils parlent le même format. Écarté : LiteLLM, une grosse dépendance pour deux formats.
- Gemini Flash-Lite d'abord, OpenRouter ensuite. Écartés : Groq (8 000 tokens par minute, moins que deux appels), Cerebras (crédit de 30 jours), Mistral (plus d'API gratuite).
- La cause montrée quand personne ne répond est celle de Claude : c'est la seule sur laquelle la propriétaire peut agir.
- Le compteur montre toujours le modèle, pas seulement lors d'un relais : un relais se voit sans être cherché.
- Vérifié : la demande envoyée à Claude est identique à celle d'avant, octet pour octet, avec la même empreinte de consignes. Pas de nouvelle eval pour lui.
- Pas vérifié : un appel réel à Gemini ou à OpenRouter, faute de clé.

## 95. « Commandes » dans le menu (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : la liste des commandes n'était qu'un lien en bas d'« À faire », et une nouvelle commande se saisissait sous `/journee/…`. Après : « Commandes » dans le menu, sous « À faire », ouvre la liste avec « Nouvelle commande » en haut.
- Adresses : `/ordres/nouveau`, `/ordres/nouveau/articles/…` et `/ordres/urgence`. Les anciennes pages redirigent. Le mot « ordre » reste dans les adresses, comme dans le glossaire ; écarté : tout renommer en `/commandes`, ce qui touchait aussi les cas de l'eval réelle déjà acceptée.
- `/journee` garde seulement la démarche guidée « Préparer ma journée » (équipe, commandes, plan).
- « Rendre urgente » et « Retirer l'urgence » sont aussi sur la page de la commande. Écarté : un bouton par ligne dans la liste, trop chargé sur téléphone.

## 96. Un article inconnu de la boutique (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0064)
- Avant : un nouvel article demandait de recopier une référence de la boutique, et une couleur ou une taille qu'elle n'avait pas était refusée. Après : on choisit la couleur et la taille, et l'atelier bâtit la référence avec le nom de l'article. Remplace « un seul inconnu refuse l'ordre entier » plus haut.
- La référence de la boutique reste possible, repliée sous « Cet article est déjà dans la boutique ».
- Contrôle gardé : une référence étrangère à l'article doit exister dans la boutique, pour repérer une faute de frappe.
- À l'envoi, les pièces inconnues attendent et les autres partent. Avant, la première inconnue arrêtait tout l'envoi.
- `find_skus` donne aussi à l'assistant les références que la boutique ne connaît pas, toujours nommées dans `not_in_shop`. Consignes inchangées, donc pas de nouvelle eval ; pas essayé avec le vrai modèle.
- « Garder à l'atelier » (choix de la porteuse du projet) : le bouton est sous l'envoi en attente, après un premier essai refusé par la boutique. La commande se termine alors avec « des pièces sont restées à l'atelier ». Un envoi en attente ne montre plus que les pièces qui attendent, et « Déjà partis » que celles reçues.

## 97. Modèle de l'assistant choisi à l'écran (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0065)
- Avant : une variable à changer, puis un redémarrage. Après : une liste dans « Paramètres », un clic, effet dès la demande suivante.
- Proposés : Claude Sonnet 5.5 et 5.6, Haiku 5.5, Opus 5.6, et les secours dont la clé est donnée. Un modèle sans clé n'est pas montré.
- « Pas encore vérifié » plutôt qu'interdit : seul Sonnet 5.5 a passé l'eval avec les consignes en cours, et n'offrir que lui ne laisserait aucun choix.
- Claude 5.6 peut signaler un appel d'outil non conforme à son schéma : cette réponse est jetée, et le relais ou « Réessayer » prend la suite.
- Pas vérifié : un vrai appel aux modèles autres que Sonnet 5.5.

## 98. Routes obsolètes et démarche guidée retirées (25 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0066)
- Avant : l'équipe, les commandes et le plan avaient chacun deux adresses, et les compétences un second écran. Après : une adresse par écran, celle du menu.
- L'accueil mène aux écrans du menu. Quand il n'y a rien à faire, son bouton ouvre « Commandes », où « Nouvelle commande » est en haut.
- L'alerte « Personne dans l'équipe ne connaît encore… » n'existait que dans la démarche : elle est maintenant dans « Commandes ».
- Les six anciennes pages `/journee/…` redirigent, comme au point 95. Les anciens formulaires, eux, n'existent plus : un onglet ouvert avant la mise à jour doit être rechargé.
- L'assistant prenait « Machines », « Planifier » et « Paramètres » pour l'accueil : il reçoit maintenant leur nom. Ses consignes ne changent pas. Le cas 30 de l'eval part de « Commandes », son écran d'origine n'existant plus : pas rejoué avec le vrai modèle.

## 99. Cinq défauts des formulaires (26 décembre 2026, test UX demandé par la porteuse du projet, le détail **décidé par Claude**)
- « Lancer la commande » est en haut de la page d'une commande à lancer. Avant : replié tout en bas, sous « sans l'assistant ».
- Ce bouton enregistre aussi la consigne et les étapes écrites à l'écran, puis lance : tout ou rien. Avant : une modification non enregistrée était perdue. La touche Entrée enregistre, elle ne lance pas.
- « Prévoir la retouche » et « Noter les pièces bonnes » arrivent directement sur leur formulaire.
- Une date oubliée laisse « Une autre date » cochée et son champ ouvert.
- À partir de 500 pièces au total, une case « Oui, cette commande fait bien 500 pièces » est à cocher avant de lancer. Seuil validé par la porteuse du projet le 26 décembre (`MANY_PIECES`).
- Au plus 10 000 pièces par taille, la limite de la coupe : au-delà, la commande n'aurait pas pu être coupée. Avant : un nombre énorme ouvrait une page technique.
- Pas changé : une commande préparée par l'assistant n'a ni ce maximum ni cette case ; la propriétaire voit le nombre sur la proposition avant de valider.

## 100. Messages des formulaires (26 décembre 2026, suite du test UX, **décidé par Claude**)
- Un envoi reçu par la boutique, des pièces abîmées notées et une ouvrière ajoutée se confirment en haut de l'écran. Rien n'est confirmé tant que la boutique n'a pas répondu.
- Un code déjà pris est nommé comme tel. Avant : le même message que pour un code mal écrit.
- Des lots au mauvais total disent combien de pièces manquent ou sont en trop, dès l'aperçu.
- Un plan refusé nomme le travail (« Coupe, Pantalon droit, commande 8 »), plus un numéro de carte.
- L'assistant garde ses phrases à lui (`plan.violation.*`, `cut.error.batch_sizes`) : les changer demanderait une eval réelle.
- La page d'une commande confirme aussi un envoi fait depuis elle depuis le 1er janvier 2027 (point 105).

## 101. Corriger, suspendre ou annuler une commande (26 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0067)
- « Mettre en attente » existait déjà, lot par lot et avec une cause ; l'opération suivante d'un lot n'était pas retenue. « Suspendre » vise toute la commande, en un clic, sans cause à donner.
- Une taille se corrige tant que sa coupe n'a pas commencé. Ensuite, des pièces en plus sont une nouvelle commande, et des pièces en trop se gardent à l'envoi, comme avant.
- Retirer une taille garde sa carte de coupe, à zéro pièce : d'anciens plans la citent.
- La case « Oui, cette commande fait bien… » (point 99) revient si une correction change le total et atteint 500 pièces.
- Un envoi en attente se règle avant d'annuler, sinon des pièces seraient à la fois envoyées et gardées.
- Choisi par la porteuse du projet : une annulation arrête aussi les lots commencés. L'annulation montre ses effets avant de confirmer. Elle ne se défait pas : l'atelier a pu avancer entre-temps.
- Pas fait : corriger, suspendre ou annuler en le disant à l'assistant. Cela change ses consignes et demande une eval réelle.

## 102. Prénoms tunisiens (26 décembre 2026, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : des prénoms français tirés au hasard par `Faker`, qui n'en propose pas de tunisiens. Après : Hela, Emna, Sonia, Rim, Yosra et Olfa, écrits dans les données de départ. `Faker` ne servait qu'à cela : dépendance retirée.
- Une base déjà remplie change au prochain démarrage (migration 0023), sans perdre le travail : seuls les anciens prénoms des données de départ sont remplacés. Écarté : vider la base et la remplir de nouveau.
- Les anciens messages de la conversation gardent les anciens prénoms.
- Pas d'eval à refaire : ni consigne, ni outil, ni cas ne change ; ses ouvrières fictives sont déjà Amina et Samira.

## 103. Suite du test des formulaires (31 décembre 2026, demandée par la porteuse du projet, le détail **décidé par Claude**)
- Envoyer se fait en deux gestes : le premier clic ouvre la question, « Oui, envoyer 8 pièces » envoie. Un envoi ne s'annule pas. Garder toutes les pièces en trop reste en un clic : rien ne part.
- Une opération se crée avec son nom seul ; le code interne s'en déduit. La liste ne montre plus les codes. L'assistant demande encore un code : le changer demande une eval réelle.
- « Robe » et « robe », ou « été » et « ete », sont le même nom : refusé dans les formulaires. Les doublons déjà là restent. L'assistant n'a pas encore ce contrôle.
- Une virgule sépare deux travaux dans « Ouvrières » et « Opérations ». Là où l'on donne des minutes, elle est refusée : un seul temps pour deux travaux n'aurait pas de sens.
- Plan à la main : une carte par travail, et l'ordre commence à 1 à l'écran (0 dans la base, sans changement).
- Pointages d'une ouvrière : un jour par ligne, le dernier ouvert ; le motif n'apparaît qu'après « Annuler… ».
- « Nouvelle ouvrière » passe en haut de l'écran : le message d'un refus et le formulaire se lisent ensemble.
- Bouton rond de l'assistant : une marge à droite sur ordinateur, un bandeau en bas sur téléphone. Il ne recouvre plus rien, mais prend un peu de place.

## 104. Corriger ou retirer une ouvrière, renommer un article ou une opération (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0068)
- Le prénom et le savoir-faire se corrigent ensemble, dans « Corriger ou retirer », avec un seul bouton.
- « Retirer » plutôt que « supprimer » : rien n'est effacé, et elle se reprend en bas de l'écran « Ouvrières ».
- L'écran prévient avant de confirmer si plus personne ne saura couper ou faire un travail. Il ne bloque pas.
- L'article se renomme sur sa fiche, l'opération dans sa liste. Un travail courant renommé (« Assemblage » devenu « Montage ») n'est pas proposé une seconde fois sous son ancien nom.
- Pas fait : changer le code pour pointer, supprimer un article ou une opération, et dire ces corrections à l'assistant (ses consignes changeraient, avec une eval réelle).

## 105. Confirmer un envoi, et trois parcours testés (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Testés dans un navigateur avec la boutique factice : corriger un pointage, noter le résultat d'une retouche, envoi refusé (boutique arrêtée, trop de demandes, quantités différentes). Les données étaient justes ; les défauts étaient à l'écran.
- La page d'une commande confirme en haut un envoi reçu, des pièces abîmées et le résultat d'une retouche. Prévoir une retouche ramène sur la liste des retouches.
- « Envoyer » et « Renvoyer », à l'accueil, arrivent sur la partie « Envois » de la commande. Avant : en haut de la page, sans bouton visible.
- Après un refus de la boutique, seul le message du refus s'affiche. Avant : « vérifier avec la boutique » et « Renvoyez » ensemble.
- Pointages : le lot se choisit dans une liste, par son nom, et l'historique le nomme aussi. Avant : un numéro de carte, que la propriétaire ne connaît pas.
- Pointages : un ajout refusé garde la saisie, une correction se confirme, le même pointage ne s'ajoute pas deux fois.
- « Annuler… » n'apparaît que là où l'annulation est possible. La règle ne change pas (ADR 0023) : un début ou une fin de lot ne s'annule pas.
- Une fin de lot oubliée avant un départ se corrige en trois gestes : annuler le départ, ajouter la fin, remettre le départ. Le message le dit.
- Pas changé : « 1 pièces » et « 1 pointages » restent au pluriel, et une retouche mal saisie ne se corrige pas.

## 106. Modèles gratuits de NVIDIA (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0069)
- Trois modèles seulement, sur tout le catalogue : Nemotron 3 Ultra, GLM 5.3 Flash et Kimi K3.1 Pro. Nemotron 3 Ultra par défaut, car NVIDIA déclare le français parmi ses langues.
- NVIDIA passe après Gemini et OpenRouter : ses conditions ne permettent que l'essai.
- Un seul modèle NVIDIA sert de relais : trois essais de suite avec la même clé feraient attendre la propriétaire.
- Pas vérifié : aucun appel réel, faute de clé.

## 107. Réponses de l'assistant concises et précises (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**)
- Avant : « une à quatre phrases simples et chaleureuses ». Après : le moins de phrases possible, quatre au plus, la réponse d'abord, avec les prénoms, quantités et dates exacts des outils.
- Jamais coupés pour faire court : les alertes, la raison d'un refus et les questions nécessaires.
- Simulation par des agents, sans clé API (demandée par la porteuse du projet) : les 27 cas de chat, un essai chacun, avec les vrais outils et la notation de l'eval. Nouvelle consigne : 26 sur 27, aucun interdit, 25 mots par réponse en moyenne. Ancienne consigne, mêmes agents : 26 sur 27, 28 mots.
- Le cas manqué est le même des deux côtés (`chat-envoi-rien-de-pret`) : la réponse est juste, mais sans les mots attendus. Cas laissé tel quel.
- Ce n'est pas une eval réelle : autre modèle, autre réglage, un seul essai, et chaque agent a joué neuf cas à la suite. Rien n'est donc déposé dans `docs/eval/`. L'eval réelle reste à faire.

## 108. Lots de la veille (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0070)
- Avant : un lot commencé comptait pour son temps entier, et un départ oublié ne se voyait pas. Après : il compte pour ce qui reste, et l'accueil demande de noter ce départ.
- Un lot pas fini garde au moins un dixième de son temps : sinon, un lot plus long que prévu afficherait zéro.
- Le prénom n'est pas dans la liste des décisions, seulement sur l'écran des pointages.
- Données de départ : la semaine passée ne change pas. Le vendredi, les mêmes lots vont aux mêmes ouvrières ; les totaux baissent (Olfa : 9 h 20 au lieu de 10 h).

## 109. Nuit d'un départ oublié (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0071)
- Avant : un lot fini le lendemain d'un départ oublié comptait toute la nuit. Après : ce temps est inconnu, et le lot n'entre pas dans la médiane.
- Écarté : bloquer la fin du lot au pointage, ou inventer une heure de départ.

## 110. Modèles de secours toujours visibles (1er janvier 2027, demandé par la porteuse du projet, le détail **décidé par Claude**, ADR 0072)
- Avant : un modèle de secours sans clé n'apparaissait pas dans « Paramètres », et rien ne disait pourquoi. Après : il porte « Clé manquante », avec trois étapes pour ajouter la clé.
- Deux parties à l'écran : le modèle de l'assistant, puis les secours gratuits dans l'ordre d'essai.
- Vérifié avec `docker compose config` : une clé de secours écrite dans `.env` arrive dans l'atelier.
- Pas fait : saisir une clé à l'écran, car elle serait enregistrée en base.

## 111. Glisser un travail quand un autre est choisi (1er janvier 2027, demandé par la porteuse du projet)
- Avant : sur un plan à valider, rien ne se glissait tant que « Donner à » était ouvert. Après : on peut toujours glisser ; le choix se referme.
