# Déroulé de la démo du 15 janvier 2027

Pour la personne qui présente, sans connaître le code. Ce document sert aussi de script pour la répétition et pour la vidéo de secours (`docs/A-FAIRE.md`, point 9). Données fictives uniquement : la semaine de démo est jouée par `python -m atelier.demo` (ADR 0030).

Durée : environ 15 minutes, plus les questions. Chaque étape donne l'écran, ce qu'on fait, ce qu'on doit voir et la phrase à dire. Les numéros de cartes et d'ordres sont toujours les mêmes sur une semaine de démo neuve, tant qu'on suit l'ordre des étapes.

Les ouvrières sont désignées ici par leur code (`C01` à `C06`). Les écrans affichent aussi un prénom fictif, tiré au hasard avec une graine fixe.

## Avant la démo (15 minutes)

1. **Lancer Docker Desktop** et attendre « Engine running ».
2. **Partir d'une semaine neuve.** Une répétition modifie la base ; la remettre au début avant chaque passage. **D'abord**, vérifier que `.env` ne contient pas `ATELIER_AUTH=desactivee` (reste d'une répétition du plan B) ; sinon, retirer la ligne. Ensuite, dans PowerShell, dans le dossier du projet :

   ```powershell
   docker compose up -d
   ```

   ```powershell
   docker volume rm atelier-demo
   ```

   ```powershell
   docker compose -f compose.yaml -f compose.demo.yaml up -d --build
   ```

   La première commande quitte le mode démo pour libérer sa base ; la deuxième efface la semaine de démo (la base habituelle n'est pas touchée) ; la troisième la rejoue. Ne jamais utiliser `docker compose down -v` : il efface la base habituelle. Détails : `docs/installation.md` §4 bis.
   **Mot de passe de démo :** mettre son haché dans `.env` une fois pour toutes (`ATELIER_OWNER_PASSWORD_HASH`, `docs/installation.md` §4 ter). Attention : `docker volume rm atelier-demo` efface aussi le mot de passe défini par la commande `definir-mot-de-passe` (il est dans la base de démo) ; seul le haché posé dans `.env` survit. Pour la démo, toujours le haché dans `.env`. Garder le mot de passe hors de l'écran (papier ou gestionnaire de mots de passe).
3. **Ouvrir http://localhost:8000**, jamais http://127.0.0.1:8000 (les envois seraient refusés). La page « Connexion de la propriétaire » s'affiche : **se connecter** (étape 0 du parcours) pour vérifier le mot de passe, puis laisser la session ouverte ou se déconnecter pour la montrer au public. En haut de chaque écran, le bandeau « Mode démo : données fictives, date simulée ». L'accueil dit « vendredi 15 janvier ». Sans bandeau, la mauvaise commande a été lancée : reprendre le point 2.
4. **Vérifier la clé de l'agent**, sans montrer ni lire la clé : dans le chat de l'accueil, écrire « Bonjour » et **Envoyer**.
   - L'agent répond : tout va bien.
   - « L'agent n'est pas configuré : aucune clé API. » ou « L'agent ne répond pas. » : voir `docs/installation.md` §5, puis cliquer **Réessayer l'agent** dans le chat. Si rien n'y fait, présenter **sans agent** (plan B de chaque étape) : tout le parcours marche sans lui.
   - Ce message de vérification reste dans la conversation. Pour une conversation vide, refaire le point 2 avant le public.
5. **Préparer trois onglets**, **après** s'être connectée (sinon les onglets de la propriétaire s'ouvrent sur la connexion) : l'accueil, **Pointage** (http://localhost:8000/pointage) et **Grand écran** (http://localhost:8000/grand-ecran). L'atelier ne s'ouvre que sur ce poste : pas de tablette pendant la démo.
6. **Ouvrir le rapport de l'eval** dans un quatrième onglet : `docs/eval/2026-12-13-avant-apres.md` (sur GitHub, ou dans l'éditeur en aperçu).

## Le parcours

### 0. Connexion de la propriétaire (1 minute)

- **Écran :** http://localhost:8000 (toujours cette adresse). Sans session, l'atelier ouvre « Connexion de la propriétaire » : un seul champ « Mot de passe », ni menu ni chat. Si la session de la préparation est encore ouverte, cliquer **Se déconnecter** dans le menu pour montrer l'écran.
- **Faire :** taper le mot de passe de démo, **Se connecter**.
- **À voir :** l'accueil, avec le bandeau « Mode démo » et « vendredi 15 janvier ». Un mot de passe faux répond après 2 secondes « Connexion refusée. Vérifiez le mot de passe et recommencez. », sans blocage.
- **À dire :** « Seule la propriétaire entre dans les écrans de décision. Les ouvrières n'ont pas de mot de passe : elles pointent avec leur code, et le pointage comme le grand écran ne mènent à aucun écran de la propriétaire. »
- **Facultatif :** dans l'onglet **Grand écran**, le lien « Connexion de la propriétaire » mène à cet écran, pas à l'accueil.
- **Plan B :** mot de passe perdu ou refusé, voir « Plans B » (ligne « 0 »).

### 1. L'accueil (1 minute)

- **Écran :** Accueil.
- **À voir :** « Bonjour, voici l'atelier aujourd'hui », « vendredi 15 janvier ». « À vous de décider » : ordre n° 2, des pièces à retoucher ; ordre n° 3, des pièces prêtes à partir en stock ; ordre n° 8, prêt à être lancé. « L'équipe du jour » : cinq ouvrières présentes, chacune avec son lot. « Les commandes en cours » : pièces prêtes sur le total, et l'échéance.
- **À dire :** « Nous sommes vendredi matin, après une semaine de travail. L'accueil dit ce qui attend une décision de la propriétaire, qui est là, et où en sont les commandes. »

### 2. Préparer ma journée, et une arrivée au pointage (2 minutes)

- **Écran :** Accueil, bloc « Préparer ma journée » : « Prochaine étape : Un souci ? ». Cliquer **Continuer**.
- **À voir :** quatre étapes : 1. Mon équipe (Fait), 2. Mes commandes (Fait), 3. Un souci ? (À faire), 4. Mon plan (Fait). Sous « Signalés » : « Carte 83 » avec la cause « Matière », et « Opération Broderie », cause « Absence » : « Personne de présent ne connaît ce travail ».
- **À dire :** « Une question par écran. Ce matin, la matière du hoodie n'est pas arrivée, et personne de présent ne sait broder. »
- **Écran :** onglet **Pointage**, « Bonjour, qui êtes-vous ? ». Taper `C06` dans « Mon code », **Continuer**, puis **J'arrive**.
- **À voir :** « … arrivée enregistrée à 09:0x. » et « Pas encore de lot prévu pour vous : la propriétaire prépare la suite. » L'écran revient seul à la saisie du code après 30 secondes.
- **À dire :** « La brodeuse arrive. Chaque ouvrière pointe elle-même avec son code ; en cas d'oubli, la propriétaire corrige en un clic dans « Mon équipe ». »
- **Écran :** retour à l'accueil, **Continuer** dans « Préparer ma journée ».
- **À voir :** le blocage « Opération Broderie, Absence » a disparu ; l'étape « 4. Mon plan » est repassée à « À faire ».
- **À dire :** « L'atelier a changé : le plan du matin ne tient plus. »

### 3. Le plan, sans agent (2 minutes)

- **Écran :** accueil, **Continuer** jusqu'à « Mon plan du jour », puis **Replanifier**.
- **À voir :** le plan proposé tout de suite, une colonne par ouvrière ; les six cartes de broderie (66, 69, 72, 75, 78, 81) chez `C06`, les finitions chez `C02`, `C04` et `C05`, avec « Nouvelle dans le plan ». La carte 83 reste « Sans ouvrière » : bloquée par la matière.
- **À dire :** « Aucune intelligence artificielle ici : le code lit les règles écrites en français, construit le plan, puis le vérifie : absentes, compétences, ordre des opérations, cartes oubliées ou en double, lot en cours non déplacé. L'atelier tourne sans agent, sans clé et sans coût. »
- **Faire :** **Valider ce plan**.
- **À voir :** « Le plan est validé : la journée est prête. »
- **À dire :** « C'est la propriétaire qui décide. Chaque proposition et chaque décision sont tracées et rejouables. »
- **Facultatif, 30 secondes : montrer un refus.** Menu, **Plan du jour**, **Faire le plan à la main**. Dans la ligne de la carte 66 (Broderie), choisir `C01`, qui ne brode pas, puis **Proposer ce plan**. À voir : « Plan refusé par la vérification : il n'est pas affiché. Raisons : », dont « Carte 66 affectée à C01, qui n'a pas la compétence. » Quitter la page sans rien valider.

### 4. Le pointage et le grand écran (1 minute 30)

- **Écran :** onglet **Pointage**. Taper `C06`, **Continuer**.
- **À voir :** « Votre prochain lot », « Broderie · lot 4 », « Veste brodée, 10 pièces », « Carte 66 », gros bouton **Je commence**. Cliquer **Je commence** : « C'est noté …, lot commencé à 09:0x. », puis retour à « Bonjour, qui êtes-vous ? ».
- **À dire :** « Aucun numéro à taper : l'écran propose le bon lot. Le code n'apparaît ni dans l'adresse ni à l'écran suivant. »
- **Écran :** onglet **Grand écran**.
- **À voir :** « Bonjour, voici les lots du moment », un tableau Prénom, Lot en cours, Lot suivant. La ligne de `C06` : Broderie, carte 66 en cours, carte 69 ensuite. La page se met à jour seule toutes les 30 secondes (sinon, recharger).
- **À dire :** « Le grand écran de l'atelier montre seulement qui fait quoi maintenant et ensuite. Ni chiffre, ni retard, ni comparaison. »

### 5. L'agent : une phrase, plusieurs changements (3 minutes)

C'est le cœur de la démo.

- **Écran :** accueil, « Discuter avec l'agent ». Écrire : « C06 est partie, reporte ses lots de broderie. Ajoute une commande urgente de 5 pantalons larges par couleur, en blanc, noir et bleu, tailles 46 à 54, après les lots en cours. », puis **Envoyer**.
- **À voir :** l'agent ne prépare rien : il demande l'échéance, et si « 5 par couleur » veut dire 5 en tout ou 5 par taille.
- **À dire :** « Il manque une date, et la quantité a deux sens. L'agent demande, il ne devine pas. »
- **Faire :** répondre « 5 en tout par couleur, une par taille, pour le 22 janvier », **Envoyer**.
- **À voir :** une seule carte, « Changements et nouveau plan ». « Ce que j'ai compris » : `C06` part maintenant ; nouvelle commande urgente, Pantalon large, 15 références × 1 = 15 pièces, pour le 22/01/2027. « Effets de bord » : le pointage de `C06`, la carte 66 en pause et gardée pour elle, la fiche figée et 15 coupes créées, 14 références ajoutées, 12 cartes qui n'ont plus d'ouvrière. « Nouveau plan : 18 cartes placées, 13 sans ouvrière » s'ouvre d'un clic.
- **À dire :** « L'agent a traduit la phrase en appels aux mêmes fonctions que les formulaires. Le code a tout simulé, sans rien enregistrer, et montre les conséquences. L'agent ne calcule ni le plan ni les totaux. »
- **Faire :** **Tout valider**.
- **À voir :** « C'est enregistré. » et le bouton **Tout annuler**.
- **À dire :** « Tout s'applique d'un coup, ou rien. Si l'atelier avait changé entre-temps, la proposition aurait été recalculée. Et tant que le travail n'a pas avancé, un clic défait tout, avec une trace au journal. »
- **Facultatif :** **Tout annuler** remet la brodeuse au travail et le plan d'avant. Dans ce cas, l'ordre n° 9 s'affiche « Annulé » et les étapes suivantes se passent sans lui.

### 6. Un blocage et sa cause (1 minute 30)

- **Écran :** menu, **Soucis**.
- **À voir :** « Blocages en cours » : Carte 83, Matière, « Cartes : 1. Ordre n° 7 » ; « Opération Broderie », Absence, « Cartes : 6. », depuis le départ de `C06`.
- **Faire :** dans « Déclarer un blocage », « Ce qui est bloqué » : **FINIT Finition** ; « Cause » : **Machine** ; **Déclarer ce blocage**.
- **À voir :** une ligne « Opération Finition, Machine, Cartes : 6. Ordre n° 3, Ordre n° 6 ». Le rappel : « Le plan suivi ne change pas tout seul : replanifier après une déclaration ou une levée. »
- **À dire :** « On regarde ce qui bloque et pourquoi : une machine, une matière, une consigne, une absence. Jamais qui. Les cartes bloquées sortent des nouveaux plans ; un lot déjà commencé reste à son ouvrière. »
- **Faire :** **Lever le blocage** sur la ligne de la finition (« la machine est réparée »).

### 7. Les pièces abîmées et la retouche (2 minutes)

- **Écran :** accueil, « À vous de décider », lien « Veste brodée, ordre n° 3 : des pièces sont prêtes à partir en stock ».
- **À voir :** « Pièces prêtes à entrer en stock » : VEST-MOL-NUIT-50, 10.
- **Faire :** ouvrir « Il y a des pièces abîmées ? ». Taper `1` dans « À retoucher » et `1` dans « À jeter ». **Noter les pièces abîmées**.
- **À voir :** les pièces prêtes passent à 8. « Pièces abîmées » : à retoucher 3 (2 de la veille, plus 1), à jeter 1. « Pièces jetées : 1. Elles ne sont pas refabriquées ; pour les remplacer, créez un nouvel ordre. »
- **À dire :** « Un seul type de défaut : à retoucher ou à jeter. Une pièce notée ne part jamais en stock. Et rien ne dit qui l'a cousue. »
- **Faire :** dans « Retouches à prévoir » : nombre de pièces 3, « Opération à refaire » **Finition**, temps estimé `30` minutes, **Créer la carte de retouche**.
- **À voir :** « Retouches » : « Carte … : Finition, VEST-MOL-NUIT-50, pièces : 3, 30 min. À faire », et « Une retouche à faire attend une ouvrière tant qu'un plan ne la lui donne pas. »
- **À dire :** « La retouche devient une carte comme les autres : le prochain plan la donne à une ouvrière qui connaît la finition. »

### 8. L'envoi en stock (1 minute)

- **Écran :** menu, **Envois** (le badge « en attente : 1 »).
- **À voir :** « Veste brodée, ordre n° 3 », VEST-MOL-NUIT-50 : 8, « Toutes ces pièces partent ensemble. », **Valider l'envoi**, puis « Reçus par la boutique » avec l'historique de la semaine.
- **Faire :** **Valider l'envoi**.
- **À voir :** « Aucune pièce prête », et en tête de « Reçus par la boutique » : 15/01/2027, Veste brodée, ordre n° 3, VEST-MOL-NUIT-50 : 8.
- **À dire :** « Les huit bonnes pièces entrent en stock à la boutique. En démo, la boutique est simulée dans l'atelier : rien ne part vers la vraie. »

### 9. Le tableau « À faire » (30 secondes)

- **Écran :** menu, **À faire**.
- **À voir :** trois colonnes : « À vous de décider » (ordre n° 2 à retoucher, ordre n° 8 prêt à être lancé), « En cours » (travail regroupé par ordre et opération), « Fait aujourd'hui » (dont « Veste brodée, ordre n° 3, 8 pièces reçues par la boutique »).
- **À dire :** « Ce tableau se range tout seul, à partir des ordres et des pointages. Personne ne déplace de carte. »

### 10. L'avant/après de l'eval (1 minute 30)

- **Écran :** l'onglet du rapport `docs/eval/2026-12-13-avant-apres.md`.
- **À montrer :** le verdict « à revoir » ; la section « Règles à l'essai » : l'échéance passe devant l'urgence ; le tableau « Comparaison » : la ligne en gras `urgent-d-abord` passe de 1/1 à 0/1, toutes les autres restent identiques ; dans « Échecs » : « carte 2 attendue avant la carte 1 ».
- **À dire :** « Les règles de planification se changent dans le dépôt, jamais à l'écran. Avant de fusionner un changement, un script rejoue des situations fictives avec le vrai modèle et compare avec la version d'avant. Ici, on a essayé de mettre l'échéance avant l'urgence : l'eval a vu qu'une commande urgente n'était plus servie d'abord. Le changement n'a pas été fusionné. »
- **Ce que ça prouve :** une modification des règles ne passe pas sans être notée, et une régression nette se voit avant d'arriver dans l'atelier. **Ce que ça ne prouve pas :** que l'agent ne se trompe jamais. Ces cas repèrent une grosse régression, pas un petit écart de qualité (`tools/eval/README.md`).
- **Facultatif :** dans un terminal, `python -m tools.eval --a-blanc` vérifie les cas sans appeler le modèle et affiche « 31 cas valides, 69 essais prévus. » Ne pas lancer l'eval réelle pendant la démo : elle appelle le vrai modèle, prend plusieurs minutes et dépend d'internet.

## Plans B

| Étape | Si ça ne marche pas | Faire |
|---|---|---|
| Toutes | Pas de bandeau « Mode démo », ou la date n'est pas le 15 janvier | Reprendre « Avant la démo », point 2. |
| 0 | « Connexion refusée » avec le bon mot de passe, ou mot de passe perdu | Plan B, une minute : ajouter la ligne `ATELIER_AUTH=desactivee` dans `.env` (ou dans `environment` de `compose.demo.yaml`, sous `ATELIER_DEMO_NOW`), puis `docker compose -f compose.yaml -f compose.demo.yaml up -d`. Le bandeau « Connexion désactivée (mode démo) » apparaît sur chaque écran : dire « En démo, je coupe la connexion ; elle reste obligatoire en dehors du mode démo. » Retirer la ligne après la démo. Autre voie, si le temps le permet : `docker compose -f compose.yaml -f compose.demo.yaml exec atelier python -m atelier.auth definir-mot-de-passe` (sans effet si `ATELIER_OWNER_PASSWORD_HASH` est dans `.env`, qui reste prioritaire). |
| 0 | « Aucun mot de passe de la propriétaire n'est défini » | Le haché manque dans `.env` ou la semaine a été régénérée après une commande `definir-mot-de-passe` : le poser (`docs/installation.md` §4 ter), ou le plan B ci-dessus. |
| 0 | « Envoi refusé : la page ne vient pas de cette adresse » | L'atelier a été ouvert par http://127.0.0.1:8000 : fermer l'onglet, ouvrir http://localhost:8000. |
| Toutes | Un onglet de la propriétaire affiche la connexion au milieu de la démo | Session close (déconnexion, 15 minutes sans action de la propriétaire, ou 8 heures après la connexion) : se reconnecter, la page demandée revient ensuite. |
| Toutes | Les données ne sont plus celles du début (répétition, fausse manœuvre) | Même chose : `docker compose up -d`, `docker volume rm atelier-demo`, puis la commande du mode démo. Compter une minute. |
| 1, 2 | La page ne s'ouvre pas | Attendre quelques secondes ; `docker compose ps` doit montrer l'atelier `healthy`. Sinon `docs/installation.md` §5. |
| 5 | Agent en panne : « L'agent n'est pas configuré : aucune clé API. » ou « L'agent ne répond pas. » | Le chat garde le message et propose les formulaires. Dire : « Si l'agent tombe, l'atelier continue : ce sont les mêmes fonctions. » **Préparer ma journée**, « Mon équipe » : **Noter absente** sur la ligne de `C06`. « Mes commandes » : **Pantalon large**, `PANT-LARGE-BLANC-46` 5 pièces, échéance 22/01/2027, cocher **Urgent**, **Créer et lancer la commande**. Puis **Replanifier** et **Valider ce plan**. |
| 5 | L'agent ne pose pas la question, ou en pose une autre | Lire « Ce que j'ai compris » à voix haute : le total affiché montre comment il a lu la phrase. Si c'est faux, **Ne pas le faire** et préciser dans le chat. |
| 3 | « Aucun plan calculé : des règles de planification ne sont pas comprises. » | `regles.txt` a été modifié : l'écran nomme la ligne à corriger. En attendant, **Faire le plan à la main**. |
| 4 | Le grand écran ne change pas | Recharger la page (il se met à jour toutes les 30 secondes). |
| 4 | Le pointage propose un autre lot que la carte 66 | Le plan validé n'est pas celui prévu. Montrer quand même **Je commence** ; l'écran propose toujours le lot du plan suivi. |
| 8 | Boutique absente | En mode démo la boutique est simulée dans l'atelier : l'envoi marche sans elle. Ne pas ouvrir http://localhost:8081, qui ne montre rien dans ce mode. |
| 8 | « Aucune pièce prête » avant d'avoir validé | L'envoi a déjà été fait (répétition) : montrer la ligne dans « Reçus par la boutique », ou régénérer les données. |
| 10 | Pas d'accès à GitHub ni à l'éditeur | Le même rapport est dans le dossier du projet : `docs/eval/2026-12-13-avant-apres.md`, lisible dans n'importe quel éditeur de texte. |
| Toutes | Rien ne marche sur le poste | Passer la vidéo de secours (ci-dessous). |

## Phrases à ne pas dire

Décisions de la propriétaire (`CLAUDE.md`) : aucune évaluation individuelle, ni rendement, retard ou classement par ouvrière.

- Ni « la plus rapide », « la meilleure », « la moins efficace », « en retard », « rendement », « productivité », « note », « classement », « évaluation » à propos d'une ouvrière.
- Ne pas dire que l'outil surveille, contrôle ou sanctionne les ouvrières. Les médianes de temps servent à planifier un lot, pas à juger une personne.
- Ne jamais demander ni inventer le motif d'une absence (« elle était malade ? »). On dit seulement « absente » ou « arrivée ».
- Ne pas dire que l'agent décide, valide ou enregistre : il propose, la propriétaire décide, le code vérifie et calcule.
- Ne pas dire que des pièces sont parties dans la vraie boutique, ni que les ouvrières pointent sur tablette : la démo tourne sur ce poste seul.
- Ne pas dire que l'eval prouve que l'agent ne se trompe jamais.
- Pas de nom de personne réelle à l'écran ni dans le chat : seulement les codes.

**À dire à la place :** « On regarde ce qui bloque, pas qui. » « Le temps estimé est le même pour toutes, puis la médiane de l'atelier après cinq lots. » « L'agent propose, la propriétaire décide. »

## Vidéo de secours

Enregistrer l'écran pendant une répétition complète, en suivant ce déroulé de l'étape 0 à l'étape 10 (sans montrer le mot de passe tapé), sur une semaine neuve et avec l'agent. Pas de son nécessaire : les phrases « À dire » se disent en direct pendant la lecture. Garder la vidéo sur le poste et sur une clé USB. Vérifier avant de l'enregistrer qu'aucune fenêtre ne montre la clé de l'agent ni le fichier `.env`.

## Ce qui a été vérifié pour écrire ce document

Le 22 décembre 2026 (tâche 7.6), étapes 1 à 6 rejouées par un script sur une semaine neuve, hors Docker, avec un agent simulé : numéros de cartes et d'ordres, contenu de la carte de l'étape 5, blocages. **Pas vérifié :** les réponses du vrai modèle, Docker, et les étapes 7 à 9 rejouées après l'étape 5.

Le 21 décembre 2026 (tâche 6.4), hors Docker, sur une base de démo jetable avec un mot de passe défini par `definir-mot-de-passe` : accueil sans session redirigé vers la connexion, mot de passe faux refusé après 2 secondes, connexion puis accueil avec « vendredi 15 janvier », pointage et grand écran ouverts sans connexion, envoi d'une autre origine refusé ; plan B `ATELIER_AUTH=desactivee` (accueil ouvert, bandeau visible) ; refus de démarrer sans `ATELIER_DEMO_NOW`. `docker compose config` lit le haché de `.env` intact. **Pas vérifié :** le démarrage Docker avec la connexion, et le parcours complet connecté (étapes 1 à 10) : à faire pendant la répétition.

Le 13 décembre 2026, sur une base de démo jetable (`alembic upgrade head`, `python -m atelier.demo` avec `ATELIER_DEMO_NOW=2027-01-15T09:00`, sans clé ni boutique), serveur lancé à la main, hors Docker. Ouverts et essayés : accueil, « Préparer ma journée » (quatre écrans), chat sans clé (message de panne et **Réessayer l'agent**), pointage (arrivée, **Je commence**, **J'ai fini ce lot**), grand écran, plan (« Replanifier » sans clé, plan manuel refusé puis accepté, validation), Soucis (déclarer puis lever un blocage), ordre n° 3 (pièces abîmées, carte de retouche), Envois, À faire, nouvelle commande de « Préparer ma journée », ordre créé par le formulaire « Ordres ».

Les cartes du chat (« Nouvel ordre », « Nouveau plan », confirmation) ont été vues avec le faux client des tests, sur une copie de la base : le vrai modèle n'a pas été appelé. Les phrases de l'agent réel ne sont donc pas reproduites ici, et le lancement dans Docker n'a pas été refait (il l'a été le 12 décembre 2026, `docs/A-FAIRE.md` point 9).
