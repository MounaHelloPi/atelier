# Déroulé de la démo du 15 janvier 2027

Pour la personne qui présente, sans connaître le code. Ce document sert aussi de script pour la répétition et pour la vidéo de secours (`docs/A-FAIRE.md`, point 9). Données fictives uniquement : la semaine de démo est jouée par `python -m atelier.demo` (ADR 0030).

Durée : environ 14 minutes, plus les questions. Chaque étape donne l'écran, ce qu'on fait, ce qu'on doit voir et la phrase à dire. Les numéros de cartes et d'ordres sont toujours les mêmes sur une semaine de démo neuve, tant qu'on suit l'ordre des étapes.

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
- **À voir :** quatre étapes : 1. Mon équipe (Fait), 2. Mes commandes (Fait), 3. Un souci ? (À faire), 4. Mon plan (Fait). Sous « Signalés » : « Carte 101 » avec la cause « Matière », et « Opération Broderie », cause « Absence » : « Personne de présent ne connaît ce travail ».
- **À dire :** « Une question par écran. Ce matin, la matière du hoodie n'est pas arrivée, et personne de présent ne sait broder. »
- **Écran :** onglet **Pointage**, « Bonjour, qui êtes-vous ? ». Taper `C06` dans « Mon code », **Continuer**, puis **J'arrive**.
- **À voir :** « … arrivée enregistrée à 09:0x. » et « Pas encore de lot prévu pour vous : la propriétaire prépare la suite. » L'écran revient seul à la saisie du code après 30 secondes.
- **À dire :** « La brodeuse arrive. Chaque ouvrière pointe elle-même avec son code ; la propriétaire ne coche pas les présentes. »
- **Écran :** retour à l'accueil, **Continuer** dans « Préparer ma journée ».
- **À voir :** le blocage « Opération Broderie, Absence » a disparu ; l'étape « 4. Mon plan » est repassée à « À faire ».
- **À dire :** « L'atelier a changé : le plan du matin ne tient plus. »

### 3. Une phrase au chat, une carte, une confirmation (2 minutes)

- **Écran :** Accueil, bloc « Discuter avec l'agent ». Écrire par exemple « 30 pantalons droits PANT-CRE-NOIR-40 pour le 12 février », puis **Envoyer**.
- **À voir :** l'agent répond par une phrase (son texte varie d'une fois à l'autre) et une carte : « Nouvel ordre : Pantalon droit », « PANT-CRE-NOIR-40 : 30 pièces », « Pour le 12/02/2027 », avec **Créer l'ordre** et **Ne pas le faire**. S'il manque une information, l'agent la demande au lieu de préparer la carte.
- **À dire :** « L'agent prépare, il ne fait rien seul. Rien n'est enregistré tant que la propriétaire n'a pas confirmé, et le code revérifie la carte à ce moment-là. »
- **Faire :** cliquer **Créer l'ordre**.
- **À voir :** « C'est enregistré. Voir l'ordre n° 9 ». L'ordre est un brouillon ; « À faire » l'affiche « prêt à être lancé ».
- **À dire :** « Sous le champ, un rappel : aucun nom de personne, seulement des codes. L'agent ne reçoit jamais les prénoms. »

### 4. Le plan : proposé, vérifié par le code, validé (2 minutes)

- **Écran :** le chat. Écrire « Propose-moi un nouveau plan », **Envoyer**. L'agent peut mettre quelques secondes.
- **À voir :** « Voici le nouveau plan. Rien ne change dans l'atelier avant votre validation. », puis une carte « Nouveau plan » : une liste par ouvrière (code et prénom), chaque carte avec son opération, la mention « Changement » sur ce qui bouge, une section « Sans ouvrière » (la carte 101, bloquée par la matière), un lien « Voir l'écran Plan », et **Valider ce plan** / **Refuser ce plan**. Les cartes de broderie vont à `C06`.
- **À dire :** « L'agent propose à partir des règles écrites en français. Le code vérifie ensuite : absentes, compétences, ordre des opérations, cartes oubliées ou en double, lot en cours non déplacé. Un plan refusé par le code n'est jamais affiché. »
- **Faire :** **Voir l'écran Plan** pour montrer les colonnes par ouvrière si on le souhaite, puis **Valider ce plan**.
- **À voir :** « C'est enregistré. » Dans « Préparer ma journée », les quatre étapes sont « Fait » et « Le plan est validé : la journée est prête. »
- **À dire :** « C'est la propriétaire qui décide. Chaque proposition et chaque décision sont tracées et rejouables. »
- **Facultatif, 30 secondes : montrer un refus.** Menu, **Plan du jour**, **Faire le plan à la main**. Dans la ligne de la carte 47 (Broderie), choisir une ouvrière qui ne brode pas, par exemple `C01`, puis **Proposer ce plan**. À voir : « Plan refusé par la vérification : il n'est pas affiché. Raisons : », dont « Carte 47 affectée à C01, qui n'a pas la compétence. » Quitter la page sans rien valider.

### 5. Le pointage et le grand écran (1 minute 30)

- **Écran :** onglet **Pointage**. Taper `C06`, **Continuer**.
- **À voir :** « Votre prochain lot », « Broderie · lot 4 », « Veste brodée, 10 pièces », « Carte 47 », gros bouton **Je commence**. Cliquer **Je commence** : « C'est noté …, lot commencé à 09:0x. », puis retour à « Bonjour, qui êtes-vous ? ».
- **À dire :** « Aucun numéro à taper : l'écran propose le bon lot. Le code n'apparaît ni dans l'adresse ni à l'écran suivant. »
- **Écran :** onglet **Grand écran**.
- **À voir :** « Bonjour, voici les lots du moment », un tableau Prénom, Lot en cours, Lot suivant. La ligne de `C06` : Broderie, carte 47 en cours, carte 69 ensuite. La page se met à jour seule toutes les 30 secondes (sinon, recharger).
- **À dire :** « Le grand écran de l'atelier montre seulement qui fait quoi maintenant et ensuite. Ni chiffre, ni retard, ni comparaison. »

### 6. Un blocage et sa cause (1 minute 30)

- **Écran :** menu, **Soucis**.
- **À voir :** « Blocages en cours » : Carte 101, Matière, « Cartes : 1. Ordre n° 7 ».
- **Faire :** dans « Déclarer un blocage », « Ce qui est bloqué » : **SURJET Surjet** ; « Cause » : **Machine** ; **Déclarer ce blocage**.
- **À voir :** une ligne « Opération Surjet, Machine, Cartes : 5. Ordre n° 5 ». Le rappel : « Le plan suivi ne change pas tout seul : replanifier après une déclaration ou une levée. » Dans « Préparer ma journée » : « L'atelier a changé depuis le dernier plan : il faut en refaire un. »
- **À dire :** « On regarde ce qui bloque et pourquoi : une machine, une matière, une consigne, une absence. Jamais qui. Les cartes bloquées sortent des nouveaux plans ; un lot déjà commencé reste à son ouvrière. »
- **Faire :** **Lever le blocage** sur la ligne du surjet (« la machine est réparée »).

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
- **À voir :** trois colonnes : « À vous de décider » (ordre n° 2 à retoucher, ordre n° 8 et ordre n° 9 prêts à être lancés), « En cours » (travail regroupé par ordre et opération), « Fait aujourd'hui » (dont « Veste brodée, ordre n° 3, 8 pièces reçues par la boutique »).
- **À dire :** « Ce tableau se range tout seul, à partir des ordres et des pointages. Personne ne déplace de carte. »

### 10. L'avant/après de l'eval (1 minute 30)

- **Écran :** l'onglet du rapport `docs/eval/2026-12-13-avant-apres.md`.
- **À montrer :** le verdict « à revoir » ; la section « Règles à l'essai » : l'échéance passe devant l'urgence ; le tableau « Comparaison » : la ligne en gras `urgent-d-abord` passe de 1/1 à 0/1, toutes les autres restent identiques ; dans « Échecs » : « carte 2 attendue avant la carte 1 ».
- **À dire :** « Les règles de l'agent se changent dans le dépôt, jamais à l'écran. Avant de fusionner un changement, un script rejoue vingt situations fictives avec le vrai modèle et compare avec la version d'avant. Ici, on a essayé de mettre l'échéance avant l'urgence : l'eval a vu qu'une commande urgente n'était plus servie d'abord. Le changement n'a pas été fusionné. »
- **Ce que ça prouve :** une modification des règles ne passe pas sans être notée, et une régression nette se voit avant d'arriver dans l'atelier. **Ce que ça ne prouve pas :** que l'agent ne se trompe jamais. Vingt cas repèrent une grosse régression, pas un petit écart de qualité (`tools/eval/README.md`).
- **Facultatif :** dans un terminal, `python -m tools.eval --a-blanc` vérifie les cas sans appeler le modèle et affiche « 28 cas valides, 60 essais prévus. » Ne pas lancer l'eval réelle pendant la démo : elle appelle le vrai modèle, prend plusieurs minutes et dépend d'internet.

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
| 3 | Agent en panne : « L'agent n'est pas configuré : aucune clé API. » ou « L'agent ne répond pas. » | Le chat garde le message et propose les formulaires. Dire : « Si l'agent tombe, l'atelier continue. » Puis menu, **Ordres**, « Créer un ordre par formulaire » : article **Pantalon droit**, échéance 12/02/2027, SKU `PANT-CRE-NOIR-40`, quantité 30, **Créer l'ordre**. À voir : « Ordre n° 9 : Pantalon droit », « Brouillon », comme par le chat. Ne pas utiliser ici « Créer et lancer la commande » de « Préparer ma journée » : il lance l'ordre, ajoute une carte de coupe et change le plan B de l'étape 4. |
| 3 | L'agent pose une question au lieu de préparer la carte | Répondre dans le chat (il manque souvent l'article, la quantité ou la date). C'est le comportement attendu : il ne devine pas. |
| 4 | Agent en panne pour le plan (« L'agent ne répond pas. Faire le plan à la main ») | **Faire le plan à la main**. La page reprend le plan validé ; il reste à remplir les cartes vides. Choisir seulement l'ouvrière, et laisser le rang vide : la carte passe après celles que l'ouvrière a déjà. Broderie, cartes 47, 69, 72, 75, 78, 81 : `C06`. Finition : 48, 70, 76 et 82 : `C02` ; 73 et 79 : `C05`. **Proposer ce plan**, puis **Valider ce plan** sur « Plan proposé, à valider » (les nouveautés portent « Nouvelle dans le plan »). Si le code refuse, lire les raisons à voix haute : c'est la vérification qu'on voulait montrer. Corriger et proposer de nouveau. |
| 5 | Le grand écran ne change pas | Recharger la page (il se met à jour toutes les 30 secondes). |
| 5 | Le pointage propose un autre lot que la carte 47 | Le plan validé n'est pas celui prévu. Montrer quand même **Je commence** ; l'écran propose toujours le lot du plan suivi. |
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

Le 21 décembre 2026 (tâche 6.4), hors Docker, sur une base de démo jetable avec un mot de passe défini par `definir-mot-de-passe` : accueil sans session redirigé vers la connexion, mot de passe faux refusé après 2 secondes, connexion puis accueil avec « vendredi 15 janvier », pointage et grand écran ouverts sans connexion, envoi d'une autre origine refusé ; plan B `ATELIER_AUTH=desactivee` (accueil ouvert, bandeau visible) ; refus de démarrer sans `ATELIER_DEMO_NOW`. `docker compose config` lit le haché de `.env` intact. **Pas vérifié :** le démarrage Docker avec la connexion, et le parcours complet connecté (étapes 1 à 10) : à faire pendant la répétition.

Le 13 décembre 2026, sur une base de démo jetable (`alembic upgrade head`, `python -m atelier.demo` avec `ATELIER_DEMO_NOW=2027-01-15T09:00`, sans clé ni boutique), serveur lancé à la main, hors Docker. Ouverts et essayés : accueil, « Préparer ma journée » (quatre écrans), chat sans clé (message de panne et **Réessayer l'agent**), pointage (arrivée, **Je commence**, **J'ai fini ce lot**), grand écran, plan (« Replanifier » sans clé, plan manuel refusé puis accepté, validation), Soucis (déclarer puis lever un blocage), ordre n° 3 (pièces abîmées, carte de retouche), Envois, À faire, nouvelle commande de « Préparer ma journée », ordre créé par le formulaire « Ordres ».

Les cartes du chat (« Nouvel ordre », « Nouveau plan », confirmation) ont été vues avec le faux client des tests, sur une copie de la base : le vrai modèle n'a pas été appelé. Les phrases de l'agent réel ne sont donc pas reproduites ici, et le lancement dans Docker n'a pas été refait (il l'a été le 12 décembre 2026, `docs/A-FAIRE.md` point 9).
