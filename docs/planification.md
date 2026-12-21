# Planification avant la démo

Légende : ☐ à faire · ◐ en cours · ☑ terminé · ⊘ hors démo (ADR 0024). Une étape à la fois ; un plan validé par étape, puis les tâches s'enchaînent (ADR 0012).
Une tâche n'est terminée que si ses critères d'acceptation sont vérifiés et que `pytest` et `ruff` sont verts.

**Démo : 15 janvier 2027.**
**Repère du 20 décembre 2026 :** le parcours simple (étape 1) fonctionne sur le poste de la propriétaire, essayé par elle. Sinon : réduire les fonctionnalités d'abord.
**Périmètre de la démo fixé le 11 décembre 2026 (ADR 0024)** : pas d'évaluation individuelle ; boutique suspendue jusqu'à la démo, pas arrêtée (tâches 1.2 et 1.8 gardées, aucun nouveau travail boutique avant la démo, la démo tourne sans elle) ; SQLite jusqu'à la démo.

## Acquis
- ☑ 0.1 Dépôt installable (`pyproject.toml`, `src/atelier`, `ruff`, `pytest`, `.env.example`).
- ☑ Intégration continue (ADR 0011).
- ☐ 0.2 à 0.7 de l'ancien J0 : repris dans la tâche 1.1.

## Étape 1 : parcours simple (terminée le 12 décembre 2026)
ordre → pointage → plan validé → début et fin de lot → fin d'ordre → stock. Toutes les pièces sont conformes à cette étape.
- ☑ **1.1 Socle.** Squelette FastAPI (`atelier.main:create_app`, route de santé, erreurs RFC 7807), configuration par variables d'environnement, i18n (catalogues JSON), SQLAlchemy 2 et première migration Alembic : article, variante, opération, fiche technique, ordre, ouvrière (code séparé du prénom), compétence, pointage, carte, plan, événement. *Critères :* migration appliquée sur SQLite vide ; journal en ajout seul prouvé par un test ; transitions interdites d'ordre et de carte refusées, chacune testée ; aucun texte d'interface hors catalogue.
- ☑ **1.2 Interface boutique.** Interface Python à deux échanges (vérifier une référence, entrée de stock) et adaptateur factice. *Critères :* SKU existant accepté quel que soit le statut de l'article, SKU inconnu refusé ; chaque envoi a son propre `batch_id`, un rejeu réutilise le même et n'ajoute rien ; un ordre peut avoir plusieurs envois.
- ☑ **1.3 Ordre et fiche technique.** Écrans de saisie : liste d'opérations, fiche par article, ordre (quantités par variante, échéance, urgence). *Critères :* référence vérifiée à la saisie ; la copie de la fiche est figée au lancement : modifier la fiche ne change pas un ordre lancé.
- ☑ **1.4 Pointage.** Écran où l'ouvrière tape son code : arrivée, départ, début et fin de lot. *Critères :* code inconnu refusé ; durées en minutes réelles ; durée réelle = médiane après 5 lots d'une opération (réglable), estimation toujours visible.
- ☑ **1.5 Coupe et lots.** Carte de coupe, saisie de la quantité coupée, création des lots. *Critères :* taille de lot par défaut réglable et ajustable ; total des lots par étape = quantité coupée.
- ☑ **1.6 Plan.** Règles en français stockées ; agent (SDK Anthropic, outils en lecture seule, sortie Pydantic, limite d'étapes, tokens relevés) ; vérificateur en code ; écran de validation avec ce qui change ; affectation modifiable ; repli manuel. *Critères :* chaque vérification (absente, compétence, ordre des opérations, lot oublié ou en double, lot en cours déplacé) a un test de refus ; un plan refusé n'est jamais affiché ; l'ancien plan reste suivi jusqu'à validation ; aucun nom envoyé au modèle ; décision tracée et rejouable ; tests avec un faux client, sans appel au vrai modèle.
- ☑ **1.7 Grand écran.** Prénom, lot en cours, lot suivant. *Critère :* ni motif, ni retard, ni note affichés (test).
- ☑ **1.8 Fin d'ordre et stock.** Envoi validé par la propriétaire via l'interface boutique. *Critères :* ordre terminé quand toutes ses pièces sont envoyées ; rejeu sans doublon.
- ☑ **1.9 Démo locale.** Docker Compose sur le poste de la propriétaire, guide d'installation en français. *Critère :* parcours simple complet essayé par la propriétaire (repère du 20 décembre). *Fait :* `compose.yaml` (atelier + boutique factice, base dans un volume), guide `docs/installation.md`, parcours complet rejoué dans les conteneurs. Scénario `docs/essai-1-9.md` rejoué dans les conteneurs le 12 décembre 2026, toutes les étapes conformes. *Validée le 12 décembre 2026 :* à la demande de la porteuse du projet, qui a délégué l'essai et la décision, Claude a rejoué tout le scénario sur `master`, aucun écart ; le lot 1 a été pointé dans un navigateur. *Non couvert :* plan par l'agent (pas de clé API), tablette.
- ☑ **1.10 Mise en forme.** Décidée par la propriétaire le 9 décembre 2026, à faire avant l'essai de la tâche 1.9. Une feuille de style servie depuis le dépôt, sans framework ni étape de compilation ; mise en page commune (en-tête, menu, messages d'erreur visibles) ; pointage et grand écran lisibles de loin et utilisables sur tablette (gros chiffres, gros boutons, contraste fort). *Critères :* chaque écran essayé à la largeur d'une tablette ; aucune dépendance nouvelle ; aucun texte d'interface hors catalogue.

## Étape 2 : absence, imprévus, sorties (fusionnée)
Plan validé par la porteuse du projet le 10 décembre 2026, commencé avant l'essai de la tâche 1.9 (les corrections issues de l'essai passent en premier). Ordre : 2.1 → 2.2 → 2.3 → 2.4.
Règles métier validées :
1. Absente = aucune arrivée pointée ce jour. L'absence justifiée relève de l'étape 4.
2. Un lot en pause est repris par une autre ouvrière seulement si le plan validé le lui affecte.
3. Au retour d'une sortie, le lot mis en pause à la sortie redémarre seul s'il lui est encore affecté.
4. Un prénom d'ouvrière dans un imprévu bloque l'envoi au modèle ; rien n'est remplacé automatiquement.
5. Un seul échange de questions et réponses par imprévu.

- ☑ **2.1 Absence et reprise d'un lot.** Lot en pause d'une absente réaffectable par le plan ; reprise au pointage si le plan validé l'affecte ; bouton « Replanifier ». ADR 0021. *Critères :* reprise acceptée quand le plan validé l'affecte, refusée sinon ; lot en pause déplacé alors que sa titulaire est présente refusé par le vérificateur ; durée du lot = somme des intervalles des deux ouvrières ; l'ouvrière qui reprend peut finir le lot. *Reste :* un lot resté « en cours » (départ oublié) n'est reprenable qu'après correction du pointage (2.4).
- ☑ **2.2 Sortie en cours de journée.** Code à la sortie et au retour, aucun motif ; lot en cours mis en pause à la sortie, repris au retour ; ouvrière sortie = absente pour le plan ; nouveau plan proposé après 30 minutes sans retour (`ATELIER_EXIT_REPLAN_MINUTES`) par une tâche de fond, sauf plan déjà en attente. Retrait d'`apscheduler`. ADR 0021. *Critères :* temps de sortie déduit du lot ; reprise au retour ; plan proposé à 30 minutes et pas avant, jamais en double ; grand écran sans sortie ni motif.
- ☑ **2.3 Imprévus.** Texte libre saisi par la propriétaire, rappel de n'écrire aucun nom ; prénoms connus refusés avant l'envoi ; reformulation et questions de l'agent, une réponse, puis plan proposé ; journée « à compléter ». ADR 0022. *Critères :* prénom dans le texte = aucun appel au modèle ; reformulation tracée et rejouable ; plan proposé vérifié par le code ; tests avec le faux client.
- ☑ **2.4 Correction des pointages.** Ajout d'un pointage oublié ou annulation, motif obligatoire ; un pointage n'est jamais modifié ; durées et médiane recalculées. ADR 0023. *Critères :* motif obligatoire ; pointage d'origine toujours lisible ; durée corrigée ; aucun outil de l'agent ne corrige.

## Étape 3 : eval des consignes et chat avec l'agent (ADR 0025)
Plan validé par la porteuse du projet le 12 décembre 2026. Ordre : 3.1 et 3.2 → 3.7 → 3.8 → 3.4 → 3.5 → 3.9 → étape 4 → 3.6. Les tâches 3.7 à 3.9 (interface, ADR 0027) sont ajoutées le 12 décembre 2026 ; plan validé par la porteuse du projet le même jour. Le chat (3.4 et suivantes) n'est fusionné qu'après l'essai de la tâche 1.9, qui valide aussi les formulaires du mode secours.

| Travail | Période visée |
|---|---|
| Essai 1.9 ; ADR 0025 ; eval (3.1, 3.2) | avant le 20 décembre 2026 |
| 3.7 Socle et accueil ; 3.8 Pointage et grand écran | 14 au 20 décembre |
| 3.4 Chat A | 21 au 28 décembre |
| 3.5 Chat B ; 3.9 Plan en colonnes | jusqu'au 2 janvier 2027 |
| Étape 4 | 3 au 10 janvier |
| 3.6 Chat C | s'il reste du temps ; abandonné en premier |
| Répétition et vidéo de secours (déroulé : `docs/demo.md`) | 11 au 14 janvier |

- ☑ 3.1 Cas YAML (situation, attendu, interdits), notation par code, 3 répétitions pour les règles interdites, rapport Markdown (réussites, échecs, coût, comparaison). Hors CI. *Fait :* `tools/eval/`, testé avec le faux client. Première exécution avec le vrai modèle acceptée le 12 décembre 2026, 21 essais sur 21 (`docs/eval/2026-12-12-blocages.md`).
- ☑ 3.2 Environ 10 cas ; un avant/après montrable. *Fait :* dix cas (sept pour le plan, trois pour les imprévus). Huit cas de chat ajoutés avec les tâches 3.4 et 3.5. Option `--regles` pour noter des règles à l'essai ; l'« avant » est le rapport `docs/eval/2026-12-12-retouche.json`. Avant/après réel le 13 décembre 2026 (`docs/eval/2026-12-13-avant-apres.md`) : avec l'échéance devant l'urgence, `urgent-d-abord` passe de 1/1 à 0/1, les 43 autres essais restent réussis, verdict « à revoir ».
- ⊘ 3.3 Écran d'édition des règles avec bouton « Tester » : hors démo (ADR 0024). Les règles se modifient dans le dépôt ; toute modification passe le script d'eval avant fusion.
- ☑ **3.4 Chat A : ordre, suivi, mode secours.** Une seule conversation, en pleine page à l'accueil et en panneau sur les autres écrans de la propriétaire ; questions de suivi ; créer et lancer un ordre. *Critères :* changer d'écran garde la conversation et la carte en attente ; l'écran ouvert est connu de l'agent ; aucun chat au pointage ni au grand écran ; rien n'est enregistré sans confirmation ; carte revérifiée par le code à la confirmation ; double clic sans double ordre ; l'agent demande ce qui manque ; prénom connu refusé avant l'envoi ; chaque panne affiche sa cause et les formulaires ; retour au chat par « Réessayer l'agent » ; conversation tracée ; tests avec le faux client. Eval réelle acceptée le 12 décembre 2026, 31 essais sur 31 (`docs/eval/2026-12-12-chat.md`).
- ☑ **3.5 Chat B : imprévus et plan.** Imprévu signalé, question et réponse, plan demandé et validé depuis le chat. *Critères :* mêmes vérifications que les écrans actuels ; un plan refusé n'est jamais affiché. Eval réelle acceptée le 12 décembre 2026, 41 essais sur 41 (`docs/eval/2026-12-12-chat-plan-2.md`), après correction de la notation qui comptait « rien n'est lancé » comme une faute.
- ✓ **3.6 Chat C (s'il reste du temps).** Opérations, articles et fiches, quantité coupée, compétences, envois. *Critère :* mêmes règles de confirmation. Une PR par sujet, avec son eval réelle. *Fait :* compétences d'une ouvrière (carte « Compétences de … », seulement ce qui change ; deux cas d'eval) ; opérations, articles et fiches (trois cas d'eval, dont « temps non inventés »). quantité coupée (deux cas d'eval, dont « quantité non reprise de la commande »). ; envois (un cas d'eval). Eval réelle de l'ensemble acceptée le 13 décembre 2026 : 58 essais sur 58, puis les deux cas restants 6 sur 6 avec les mêmes consignes, après la recharge du crédit (`docs/eval/2026-12-13-chat-c.md`, `docs/eval/2026-12-13-chat-c-fin.md`).
- ☑ **3.7 Interface : socle et accueil.** Couleurs et composants communs appliqués à tous les écrans de la propriétaire ; htmx dans le dépôt ; accueil : équipe du jour, commandes en cours, ce qui attend une décision, emplacement du chat. *Critères :* aucun texte en dur ; contraste vérifié ; tous les formulaires marchent sans JavaScript ; aucun appel réseau extérieur ; aucun chiffre par ouvrière ; regardé sur ordinateur et à la largeur d'une tablette.
- ☑ **3.8 Interface : pointage et grand écran.** Code, puis prénom et lot proposé ; gros boutons ; retour automatique à la saisie du code ; grand écran aux mêmes couleurs, mis à jour tout seul. *Critères :* aucun numéro à taper dans le parcours normal ; code absent de l'adresse et de l'écran suivant ; un lot de plus ou hors plan reste pointable ; mêmes refus qu'aujourd'hui ; grand écran : mêmes données qu'aujourd'hui, rien de plus.
- ☑ **3.9 Interface : plan en colonnes.** Une colonne par ouvrière, des cartes avec article, opération et lot ; changer une affectation depuis la carte ; ce qui change bien visible avant validation. *Critères :* même vérification par le code ; un plan refusé n'est jamais affiché ; aucun total ni comparaison entre ouvrières ; utilisable au clavier. Réduite aux couleurs du socle si le temps manque.
- ◐ **3.10 Démarche guidée « Préparer ma journée »** (avant la démo, après l'étape 4 et avant 3.6 ; décision de la porteuse du projet du 12 décembre 2026 ; plan validé le même jour). Pages Jinja et htmx (ADR 0027), une question par écran : équipe, commandes (article et variantes ajoutés sur place), imprévus et blocages, plan à valider. Un ADR complétera l'ADR 0025 : ces écrans servent aussi quand l'agent fonctionne. *Critères :* depuis une base sans article ni commande, on arrive à un plan validé sans passer par le menu ; l'accueil indique la prochaine étape ; étape déjà remplie signalée, reprise possible après interruption ; un message d'erreur dit quoi faire ; mêmes fonctions et mêmes contrôles que les écrans actuels ; présence donnée par le pointage ; marche sans JavaScript et sans agent (plan à la main) ; aucun texte en dur ; essayée par une personne qui ne connaît pas l'outil. *Fait :* les quatre écrans (ADR 0031). *Reste :* l'essai par une personne qui ne connaît pas l'outil.

## Étape 4 : défauts, blocages, données générées (périmètre de la démo, ADR 0024)
Plan et règles métier validés par la porteuse du projet le 12 décembre 2026. Ordre : 4.1 → 4.2 → 4.3 → 4.4.
- ☑ **4.1 Pièces abîmées (ADR 0028).** Un seul type de défaut, sans classe ni seuil ; avant l'envoi : combien à retoucher, combien à jeter. *Critères :* une pièce notée ne part jamais en stock ; sans saisie, la pièce est bonne ; un double clic ne compte qu'une fois ; l'ordre se termine sans les pièces jetées, dont le nombre est affiché ; aucun lien avec une ouvrière.
- ☑ **4.2 Retouche (ADR 0029).** Carte du plan avec opération à refaire et temps estimé choisis par la propriétaire ; fin « vendable » ou « rebut » ; envois partiels, ordre « partiellement livré ». *Critères :* toute ouvrière compétente peut la faire, et elle seule ; une retouche oubliée fait refuser le plan ; une pièce retouchée ne part qu'une fois, après l'avis de la propriétaire ; un double clic ne crée qu'une carte ; l'ordre se termine une fois les retouches jugées et les pièces bonnes envoyées ; aucun résultat relié à une ouvrière. Eval réelle acceptée le 12 décembre 2026, 44 essais sur 44 (`docs/eval/2026-12-12-retouche.md`).
- ☑ **4.3 Blocages et leur cause** (absence, machine, matière, consigne…) affichés à la propriétaire. *Critères :* une cause par blocage ; « machine » est une cause sans table des machines ; aucune note, aucun classement, aucune évaluation ; pas d'horaire ni de seuil. *Fait :* déclaration et levée, plan (ADR 0026) ; vue d'ensemble à l'écran Blocages, avec le travail qu'aucune ouvrière présente ne sait faire, sans jamais dire qui est absente.
- ☑ **4.4 Mode démo (ADR 0030).** Générateur d'une semaine de données (`Faker`, graine fixe, rejouable) et date simulée. *Critères :* la semaine est identique à chaque génération ; une base déjà remplie est refusée ; aucun appel au modèle ni à la boutique ; sans réglage, rien n'est simulé. *Fait :* essayé dans Docker le 12 décembre 2026 (démarrage, écrans, envoi, redémarrage).

### Navigation (demande de la porteuse du projet, plan validé le 12 décembre 2026)
Ordre : 4.5 → 4.6 → 4.7, une PR chacune.
- ☑ **4.5 Menu latéral.** Commandes et articles séparés de l'équipe ; écrans de l'atelier à part. *Critères :* la rubrique ouverte est marquée ; menu derrière un bouton sur un écran étroit ; marche sans JavaScript ; ni menu ni chat au pointage et au grand écran.
- ☑ **4.6 Tableau « À faire ».** Trois colonnes rangées par le code : à décider, en cours, fait aujourd'hui. *Critères :* mêmes décisions qu'à l'accueil ; aucune carte ne nomme une ouvrière ; lecture seule.
- ☑ **4.7 Page Envois.** Les envois de tous les ordres au même endroit. *Critères :* mêmes contrôles que l'écran de l'ordre ; aucun nouvel échange avec la boutique ; rejeu sans doublon.

## Étape 6 : rôles et gardes de routes, version allégée avant la démo (proposée le 21 décembre 2026, ADR 0034, à valider)
Décision de la porteuse du projet (21 décembre 2026) : gestion des rôles simple, faite **avant la démo du 15 janvier 2027** (remplace la décision du 5 décembre 2026). Rien n'est codé. Ordre : 6.1 → 6.2 → 6.3 → 6.4, une PR chacune, tests d'abord. Le reste va à l'étape 6 bis. L'étape 5 reste « Hors démo ».

**Démo :** `docs/demo.md` gagne une étape « connexion » (au début, mot de passe de démo pris dans l'environnement) et la démo est répétée en entier avec la connexion avant le 15 janvier.

**Inventaire des routes (21 décembre 2026, `create_app`) :** 69 routes déclarées (26 GET, 43 POST), plus `/static` et 4 routes de documentation automatiques (`/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`). Garde proposée : **P** = public (poste), **R** = propriétaire, **X** = coupée.
- **Public (P) :** `GET /health` (main) ; `/static` ; `GET POST /pointage` (pointage) ; `GET /grand-ecran` (grand écran).
- **Coupées (X) :** `/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`.
- **Accueil et chat (R) :** `GET /` ; `POST /chat`, `/chat/reessayer`, `/chat/cartes/{card_id}/confirmer`, `/chat/cartes/{card_id}/refuser` ; `GET /a-faire`.
- **Démarche « Préparer ma journée » (R) :** `GET /journee`, `GET POST /journee/equipe`, `POST /journee/equipe/{worker_id}`, `GET /journee/commandes`, `POST /journee/articles`, `GET /journee/articles/{article_id}`, `POST /journee/articles/{article_id}/fiche`, `POST /journee/articles/{article_id}/commande`, `POST /journee/ordres/{order_id}/lancer`, `GET /journee/plan`, `GET /journee/soucis`, `POST /journee/soucis/aucun`, `POST /journee/soucis/blocage`, `POST /journee/soucis/blocages/{blockage_id}/lever`, `POST /journee/soucis/imprevu`.
- **Commandes et articles (R) :** `GET POST /operations`, `GET POST /articles`, `GET POST /articles/{article_id}/fiche`, `GET POST /ordres`, `GET /ordres/{order_id}`, `POST /ordres/{order_id}/etapes`, `POST /ordres/{order_id}/lancer`, `GET /ordres/{order_id}/coupe`, `POST /ordres/{order_id}/coupe/{card_id}`, `POST /ordres/{order_id}/pieces-abimees`, `POST /ordres/{order_id}/pieces-abimees/annuler`, `POST /ordres/{order_id}/retouches`, `POST /ordres/{order_id}/retouches/{card_id}`, `POST /ordres/{order_id}/envois`, `POST /ordres/{order_id}/envois/{shipment_id}/renvoyer`, `GET /envois`.
- **Équipe (R) :** `GET POST /ouvrieres`, `GET POST /ouvrieres/{worker_id}/competences`, `GET POST /ouvrieres/{worker_id}/pointages`, `POST /ouvrieres/{worker_id}/pointages/{punch_id}/annuler`.
- **Plan (R) :** `GET /plan`, `POST /plan/proposer`, `POST /plan/{plan_id}/valider`, `POST /plan/{plan_id}/refuser`, `POST /plan/{plan_id}/affectation`, `GET POST /plan/manuel`.
- **Blocages et imprévus (R) :** `GET POST /blocages`, `POST /blocages/{blockage_id}/lever`, `GET POST /imprevus`, `GET /imprevus/{incident_id}`, `POST /imprevus/{incident_id}/lecture`, `POST /imprevus/{incident_id}/journee`, `POST /imprevus/{incident_id}/plan`.
- **Nouvelles routes :** `GET POST /connexion` (P), `POST /deconnexion` (R). Pas d'écran de premier lancement : le mot de passe se crée par commande locale (ADR 0034 point 3). Sans mot de passe défini, tout est refusé sauf `/health`.

Tâches :
- ☐ **6.1 Inventaire, garde par défaut et test.** Dépendance globale « propriétaire exigée », liste blanche dans un seul module (`/pointage`, `/grand-ecran`, `/connexion`, `/health`, `/static`), documentation automatique coupée. La garde accepte encore tout (interrupteur interne) jusqu'à la 6.2. *Critères :* test qui parcourt `app.routes` et échoue si une route n'est ni gardée ni dans la liste blanche, ou si la liste blanche nomme une route absente ; `/docs`, `/redoc`, `/openapi.json` renvoient 404 ; aucun écran changé.
- ☐ **6.2 Mot de passe, connexion, session, déconnexion.** Module `atelier.auth` (scrypt `n=2**15, r=8, p=1`, `maxmem` explicite, paramètres stockés avec le haché, `hmac.compare_digest`) ; commandes `definir-mot-de-passe` et `hacher` ; `ATELIER_OWNER_PASSWORD_HASH` prioritaire ; `/connexion`, `POST /deconnexion`, table `owner_session` (empreinte seulement), cookie `HttpOnly` + `SameSite=Strict`, 12 heures fixes ; migration Alembic ; la garde devient active ; fixture de session pour les tests existants. *Critères :* deux hachés du même mot de passe diffèrent et se vérifient avec leurs paramètres ; mot de passe faux, moins de 10 caractères, saisies différentes refusés ; sans mot de passe défini, toute route sauf `/health` répond 503 avec la commande à lancer ; chaque route R sans session refusée (page → 303 vers `/connexion` avec `suite` local seulement, htmx → 401 `HX-Redirect`, POST → 401 sans effet en base) ; routes P accessibles sans session ; session expirée ou close refusée ; nouveau jeton à chaque connexion ; redéfinir le mot de passe clôt les sessions ; chat et cartes refusés sans session ; textes dans le catalogue ; `.env.example` à jour ; aucune dépendance nouvelle ; tous les tests existants verts.
- ☐ **6.3 Contrôle d'origine et journal.** Tout POST exige `Origin` ou, à défaut, `Referer` du même hôte (fixture de tests) ; délai fixe de 2 secondes sur chaque échec de connexion ; événements `owner_login`, `owner_login_failed`, `owner_logout`, `access_denied`, `owner_password_set`. *Critères :* POST `/pointage` et POST R d'une autre origine, ou sans `Origin` ni `Referer`, refusés (403) sans effet en base ; POST avec seulement un `Referer` du même hôte accepté ; formulaires sans JavaScript toujours valables ; échec de connexion répondu après 2 secondes (horloge simulée), message neutre, aucun verrouillage ; aucun mot de passe, haché ni jeton au journal (test qui cherche le mot de passe de test) ; `access_denied` sans paramètres ni corps ; journal en ajout seul.
- ☐ **6.4 Mode démo, documentation et essai.** `ATELIER_AUTH` (`active` par défaut, `desactivee` seulement avec `ATELIER_DEMO_NOW`), bandeau, `auth_disabled_start` ; test des fichiers compose ; `docs/demo.md` (étape « connexion », plan B), `docs/installation.md`, `docs/CHOIX.md` §5, `docs/A-FAIRE.md` point 4, SPEC §2, `docs/glossaire.md` (connexion, session). *Critères :* sans réglage, garde active ; `desactivee` sans `ATELIER_DEMO_NOW` et valeur inconnue refusent le démarrage ; bandeau sur chaque écran si désactivée, absent sinon ; test qui lit `compose.yaml` et `compose.demo.yaml` et échoue si un port publié n'est pas préfixé `127.0.0.1:` ; parcours de démo rejoué de bout en bout connecté, dans Docker ; une ouvrière au poste n'atteint aucun écran R ; grand écran affiché sans connexion.

## Étape 6 bis : après la démo (rôles, obligatoire avant tout hébergement)
Reporté de l'étape 6 par la porteuse du projet (21 décembre 2026), ADR 0034 point 9. Plan détaillé à proposer après la démo.
- ⊘ Jeton CSRF lié à la session (champ caché par macro Jinja, en-tête `X-CSRF-Token` pour htmx, cookie temporaire pour `/connexion`).
- ⊘ Délai progressif des échecs : connexion par adresse, pointage par adresse et par code, plafonné, compteur en base ; remplace le délai fixe de 2 secondes.
- ⊘ Commande `python -m atelier.auth debloquer` (efface les compteurs, tracé `auth_counters_cleared`).
- ⊘ Expiration paramétrable (`ATELIER_SESSION_HOURS`) et cookie `Secure` réglable (`ATELIER_COOKIE_SECURE`, vrai obligatoire avant hébergement).
- ⊘ Plusieurs comptes.

## Hors démo : pause sur consigne et première pièce (étape 5)
- ⊘ 5.1 Pause sur consigne : correction tracée, replanification, reprise. Après la démo (ADR 0024).
- ⊘ 5.2 Première pièce bloquante, une fois par opération et par commande. Après la démo (ADR 0024).

## S'il reste du temps
Correction après coupe, documents imprimables, tableau de bord.

## Après la démo
QR et lecteur, nettoyage, métrage et retrait, heures supplémentaires, arabe, mode sans boutique, comparaison de modèles avec l'eval.

Interface en React (décision de la porteuse du projet du 12 décembre 2026) : demande un nouvel ADR, car l'ADR 0027 retient htmx.

## Décisions à prendre avant un usage réel
- Autorisation INPDP et avis juridique.
- Hébergement, région et sauvegardes (ADR 0017).
- Une seconde clé API éventuelle pour la comparaison de modèles.

## Idées (hors étape)
- CI : vérifier la migration Alembic sur SQLite vide (tâche 1.1). Le test de contrat de l'adaptateur HTTP tourne en CI depuis la tâche 1.8 (`tests/test_shop_http.py`) ; les tests propres au serveur factice (`tools/boutique-mock/tests`) restent hors CI.
- Envoi : quantités choisies par la propriétaire (aujourd'hui toutes les pièces prêtes partent ensemble) ; nouvel essai automatique après `Retry-After` (aujourd'hui bouton « Renvoyer »).
- Carte oubliée en cours la veille : corrigée par la propriétaire depuis la tâche 2.4 (départ ajouté). Reste à décider : signaler à la propriétaire, chaque matin, les lots restés en cours la veille ?
- Seuil de la médiane réglable à l'écran (aujourd'hui variable `ATELIER_MEDIAN_MIN_BATCHES`).
- Coupe (tâche 1.5) : quantité coupée à 0 (refusée pour l'instant) et quantité coupée supérieure à la commande (acceptée) : règles à confirmer par la propriétaire.
- Taille de lot par défaut réglable à l'écran (aujourd'hui variable `ATELIER_DEFAULT_BATCH_SIZE`).
- Rejeu automatique du scénario `docs/essai-1-9.md` contre les conteneurs (le rejeu du 12 décembre 2026 a été fait par un script jetable qui soumet les formulaires des pages) : test de fumée avant chaque démo.
- Pointage : la responsable d'atelier peut corriger un pointage quand une ouvrière a oublié de pointer sa carte (début ou fin de lot), avec motif tracé (à rapprocher de la tâche 2.4). Rôle « responsable d'atelier » à préciser : la SPEC ne connaît que la propriétaire et les ouvrières.
- Pointage : la responsable d'atelier peut générer pour une ouvrière un code temporaire, valable seulement la journée en cours (code oublié), tracé.
- Plan (tâche 1.6) : un lot en cours réaffecté parce que son ouvrière est absente ne peut pas encore être fini par la nouvelle (fin de lot réservée à celle qui l'a commencé) : reprise à traiter en 2.1.
- Plan : règles version 1 enregistrées au premier affichage de `/plan` ; les enregistrer à l'installation (migration ou démarrage). Index uniques partiels du plan à vérifier sur PostgreSQL avant l'hébergement.
- Coût de l'agent : activer le cache de prompt (consigne et outils, environ 11 000 tokens renvoyés à chaque message du chat). Estimation du 13 décembre 2026 : 10 à 25 $ par mois sans cache, moins de 5 $ avec. Toucher au chat : l'eval passe avant fusion.
