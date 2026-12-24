# Installer et essayer la démo locale

Pour la propriétaire de l'atelier : installer l'atelier sur son poste et essayer le parcours simple, de l'ordre de fabrication à l'entrée en stock à la boutique. Données fictives uniquement. Décision : ADR 0017.

La démo lance trois programmes : **l'atelier** (http://localhost:8000), **sa base de données** PostgreSQL, et **une boutique factice** (http://localhost:8081) qui joue le rôle de la vraie boutique. Rien n'est envoyé à la vraie boutique.

L'atelier, sa base et la boutique ne s'ouvrent **que sur ce poste** : ni tablette ni autre ordinateur ne peut s'y connecter (ports liés à `127.0.0.1`), car la connexion de la propriétaire est une version allégée, pas prête pour un réseau (ADR 0034). Les écrans de la propriétaire demandent son mot de passe (§4 ter) ; le pointage et le grand écran restent ouverts sans connexion. Pour la démo, le pointage et le grand écran s'essaient donc dans d'autres onglets du même navigateur.

## 1. Une seule fois : installer

1. Installer **Docker Desktop** (https://www.docker.com/products/docker-desktop/), version récente (Docker Compose 2.24.4 ou plus : `docker compose version` l'affiche), et le lancer. Attendre que la baleine, en bas de l'écran, indique « Engine running ».
2. Récupérer le dossier du projet (copie fournie, ou `git clone`).
3. *Facultatif :* pour écrire à l'agent en texte libre, créer dans le dossier du projet un fichier nommé `.env` contenant une seule ligne :

       ANTHROPIC_API_KEY=la-clé-fournie

   Sous Windows, le Bloc-notes ajoute souvent `.txt` sans le montrer : à l'enregistrement, choisir « Type : Tous les fichiers » et vérifier que le nom est exactement `.env`, sinon la clé est ignorée sans message.

   Autre possibilité, la plus simple : enregistrer la clé dans les variables d'environnement du compte Windows, sous le nom `ANTHROPIC_API_KEY`. Il n'y a alors aucun fichier à créer : l'atelier la retrouve seul, et pour Docker, démarrer avec `tools/docker/demarrer.ps1` (étape 2).

   Ce fichier reste sur le poste : il n'est jamais envoyé dans le dépôt ni dans l'image. Sans lui, tout fonctionne par formulaire, plan compris ; seul le texte libre, dans l'assistant, demande l'agent.

## 2. Démarrer

Ouvrir un terminal (PowerShell sous Windows) dans le dossier du projet, puis :

    docker compose up -d --build

Si la clé est enregistrée dans Windows, démarrer plutôt avec ce script, qui la transmet à Docker (ajouter `-Secours` pour le plan B du §4 ter) :

    powershell -ExecutionPolicy Bypass -File tools/docker/demarrer.ps1

La première fois, compter quelques minutes : Docker télécharge PostgreSQL, puis l'atelier se remplit de **données de départ** fictives (ouvrières, machines, articles, commandes, une semaine de travail terminée la veille au soir). Une base déjà remplie n'est jamais touchée. Ensuite, définir le mot de passe de la propriétaire (§4 ter) si ce n'est pas fait, puis ouvrir http://localhost:8000 dans le navigateur et se connecter. Sans mot de passe défini, chaque page affiche la commande à lancer.

**Toujours ouvrir http://localhost:8000**, jamais http://127.0.0.1:8000 : pour le navigateur ce sont deux adresses différentes, et un formulaire ouvert par l'une et envoyé vers l'autre est refusé (403, « Envoi refusé ») : l'atelier compare l'origine de chaque envoi (`Origin`, sinon `Referer`) à l'adresse demandée, nom et port (schéma http ou https, casse ignorée) (ADR 0034 point 5, tâche 6.3).

La base de l'atelier est gardée entre deux démarrages (volume Docker `atelier-postgres`), même après `docker compose down` ou une mise à jour. La boutique factice, elle, **oublie tout à chaque démarrage** (redémarrage du poste, `docker compose up -d --build`, plantage) : c'est voulu, mais l'atelier, lui, se souvient de ses envois.

## 3. Essayer le parcours simple

Le menu, à gauche (derrière un bouton sur un écran étroit), a cinq entrées : **Accueil**, **À faire**, **Planifier**, **Assistant** et **Plus**. L'atelier est déjà rempli par les données de départ : pour aller vite, commencer à l'étape 5, avec les codes `C01` à `C06`. Les étapes 1 à 4 montrent comment ajouter une ouvrière, une machine, un article ou une commande.

1. **Ouvrières** (« Plus », http://localhost:8000/ouvrieres) : ajouter deux ou trois ouvrières fictives, avec un prénom, un code et ce qu'elles savent faire. Au moins une sait couper, et chaque travail a au moins une ouvrière.
2. **Machines** (« Plus », http://localhost:8000/machines), facultatif : un nom et le travail qu'elle fait. Une panne arrête un travail seulement si aucune autre machine ne le fait.
3. **Articles** (« Plus », http://localhost:8000/articles) : ajouter « Hoodie oversize », **Continuer**, puis les minutes par pièce, par exemple Assemblage 10 et Finition 4. Laisser à zéro ce qui ne sert pas. **Enregistrer**.
4. **Commande** (« À faire », **Nouvelle commande**) : choisir l'article, taper une référence de la boutique factice et une quantité, par exemple `HOOD-MOL-BLEU-48`, 25 pièces, **Continuer**, choisir la date, puis **Lancer la commande**. Autres références connues : `PANT-CRE-NOIR-40`, `VEST-MOL-NUIT-50`. Une autre est refusée : c'est la vérification de la référence.
5. **Pointage** (http://localhost:8000/pointage), dans un autre onglet : chaque ouvrière tape son code, **Continuer**, puis **J'arrive**.
6. **Planifier** (http://localhost:8000/planifier) : ajouter la commande par **Ajouter** ou en la glissant (sans choix, le plan prend tout), **Préparer le plan**, puis **Valider ce plan**. Le code construit le plan, sans agent. Pour donner un travail à une autre ouvrière : cliquer dessus ou le glisser.
7. **Coupe** : au pointage, la coupeuse tape son code, **Je commence**, puis, une fois la coupe faite, son code et **J'ai fini ce lot**. Dans « À faire », **Préparer les lots** : vérifier les pièces coupées et la taille des lots, puis **Créer les lots**.
8. **Planifier** de nouveau : **Préparer le plan** pour placer les lots, puis **Valider ce plan**.
9. **Grand écran** (http://localhost:8000/grand-ecran), dans un autre onglet : chaque ouvrière présente, son travail en cours et le suivant.
10. **Production** : au pointage, pour chaque lot, le code puis **Je commence**, ensuite le code puis **J'ai fini ce lot**. L'écran propose le bon lot ; **Commencer un autre lot** montre les autres lots possibles.
11. **Envois** (« Plus », http://localhost:8000/envois) : **Envoyer 25 pièces**. Quand toutes les pièces sont envoyées, la commande est « Terminé » (« À faire », **Toutes les commandes, même terminées**).
12. **Stock à la boutique** : vérifier ce que la boutique factice a reçu, par exemple http://localhost:8081/_mock/stock/HOOD-MOL-BLEU-48. À faire **juste après l'envoi, sans redémarrer** : après un redémarrage, la boutique factice affiche 0 même si l'envoi a bien eu lieu. Un SKU mal tapé affiche « SKU inconnu ».

**Quand quelque chose change**, il y a un formulaire là où ça se passe :

- une absence : « Ouvrières », **Noter absente** ;
- une panne : « Machines », **Noter en panne** ;
- une matière ou une consigne qui manque : « À faire », sur la commande, **Quelque chose manque ?** ;
- une urgence : accueil, **Commande urgente**.

**Ou le dire à l'assistant** (il faut la clé), avec les codes des ouvrières, jamais leur prénom : par exemple « A1 est partie, reporte ses lots ». Il montre ce qu'il a compris, les effets et le nouveau plan. Rien n'est enregistré avant **Tout valider**, et **Tout annuler** revient en arrière tant que le travail n'a pas avancé. Sous la conversation, un compteur montre les tokens, le contexte et les outils appelés ; il se masque dans « Paramètres ».

Pour noter ce qui ne va pas : l'écran, ce qui a été fait, ce qui était attendu. Pas de nom réel dans les notes.

## 4. Arrêter, reprendre, repartir de zéro

- Récupérer la dernière version : `git pull`, puis redémarrer comme au §2.
- Arrêter : `docker compose stop`. Reprendre : `docker compose up -d`.
- Après une mise à jour du projet : `docker compose up -d --build`.
- **Repartir des données de départ** (efface tout ce qui a été fait dans l'atelier, mot de passe compris s'il n'est pas dans `.env`) :

      docker compose down
      docker volume rm atelier-postgres
      docker compose up -d

  Ne pas utiliser `docker compose down -v`, qui efface aussi l'ancienne base SQLite.
- **Sauvegarder** l'atelier dans le fichier `atelier.dump` du dossier du projet :

      docker compose exec postgres pg_dump -U atelier -Fc -f /tmp/atelier.dump atelier
      docker compose cp postgres:/tmp/atelier.dump atelier.dump

- **Revenir à cette sauvegarde** (remplace l'atelier actuel) :

      docker compose stop atelier
      docker compose cp atelier.dump postgres:/tmp/atelier.dump
      docker compose exec postgres pg_restore -U atelier -d atelier --clean --if-exists --single-transaction /tmp/atelier.dump
      docker compose up -d

**Mot de passe de la base :** `atelier` par défaut, car elle n'est joignable que depuis ce poste. Pour en choisir un autre, ajouter `ATELIER_DB_PASSWORD=…` dans `.env` **avant le premier démarrage** : ensuite, il est gardé dans le volume.

**Voir la base dans pgAdmin ou DBeaver**, l'atelier démarré :

| Réglage | Valeur |
|---|---|
| Hôte (*Host*) | `localhost` |
| Port | `5433` |
| Base (*Database*, *Maintenance database*) | `atelier` |
| Utilisateur (*Username*) | `atelier` |
| Mot de passe | celui de `ATELIER_DB_PASSWORD` dans `.env` ; sans cette ligne, `atelier` |

- **DBeaver** : « Nouvelle connexion », « PostgreSQL », remplir ces cases, « Tester la connexion ». Il propose de télécharger son pilote la première fois : accepter.
- **pgAdmin** : clic droit sur « Servers », « Register », « Server… » ; un nom au choix dans « General », le reste dans « Connection ». Si pgAdmin tourne lui-même dans Docker, l'hôte est `host.docker.internal`.
- Les tables sont dans `atelier`, « Schemas », « public », « Tables ».

Y regarder sans modifier : un changement fait là ne passe par aucune vérification de l'atelier. Le plan B a sa propre base SQLite, elle ne se voit pas ici.

## 4 bis. Reprendre une ancienne base SQLite

Seulement pour garder ce qui a été saisi avant le passage à PostgreSQL. Sans cela, l'atelier s'ouvre avec les données de départ, et l'ancienne base reste intacte dans le volume `atelier-donnees`.

La reprise demande une base vide, donc avant le premier démarrage, ou après avoir effacé la nouvelle base :

    docker compose down
    docker volume rm atelier-postgres
    docker compose build
    docker compose run --rm atelier sh -c "alembic upgrade head && python -m atelier.sqlite_import /data/atelier.db"
    docker compose up -d

Le message « Ancienne base reprise » donne le nombre de lignes copiées et relues. Le mot de passe de la propriétaire suit. À la première installation, `docker volume rm` répond que le volume n'existe pas : c'est normal.

**Sans Docker**, en PowerShell, sur une base SQLite neuve :

    $env:DATABASE_URL = "sqlite:///essai.db"
    alembic upgrade head
    python -m atelier.demo
    python -m atelier.auth definir-mot-de-passe
    uvicorn --factory atelier.main:create_app

## 4 ter. Mot de passe de la propriétaire

**À la première connexion**, ouvrir http://localhost:8000 sur le poste de l'atelier : l'écran « Bienvenue ! Créez votre mot de passe » demande de le taper deux fois, puis l'atelier s'ouvre. Le faire **dès l'installation** : tant qu'il n'existe pas, la première personne qui ouvre l'atelier sur ce poste le choisit. L'écran ne sert qu'une fois, et seulement à cette adresse.

Le mot de passe fait au moins 10 caractères. Il n'est jamais écrit en clair, ni dans le dépôt ni dans `.env` : seulement son haché. Deux autres façons de le poser, en secours, pour le changer ou s'il est oublié ; la seconde gagne si les deux existent.

**1. Dans la base, par une commande**, l'atelier démarré (saisie masquée, deux fois ; la relancer remplace l'ancien et ferme les sessions ouvertes) :

    docker compose exec atelier python -m atelier.auth definir-mot-de-passe

**Avec Docker, ne pas oublier `docker compose exec atelier`** : sans ce début, la commande écrit dans une autre base, sur le poste, et rien ne change dans l'atelier. La commande affiche la base qu'elle a modifiée : avec Docker, elle commence par `postgresql`.

Sans Docker, dans le même dossier et avec la même `DATABASE_URL` que le serveur :

    python -m atelier.auth definir-mot-de-passe

Effacer la base efface aussi ce mot de passe, et l'écran de création revient ; la seconde façon l'évite.

**2. Dans `.env`** : le mot de passe survit même à un effacement de la base. Produire le haché (saisie masquée, deux fois ; s'affiche sur une ligne qui commence par `scrypt:`) :

    python -m atelier.auth hacher

puis l'ajouter dans `.env`, à côté de la clé de l'agent, **sans guillemets ni espace** :

    ATELIER_OWNER_PASSWORD_HASH=scrypt:32768:8:1:...

Le haché ne contient jamais `$` : Docker Compose le lit tel quel, sans échappement (vérifié par un test et par `docker compose config`). Après une modification de `.env`, relancer la commande de démarrage (`docker compose up -d`). Un haché mal copié donne, sur chaque page, « ATELIER_OWNER_PASSWORD_HASH n'est pas un haché valable » : le refaire.

**Fin de session :** la session se ferme après 15 minutes sans action de la propriétaire, et au plus tard 8 heures après la connexion ; un formulaire commencé puis laissé plus de 15 minutes est à ressaisir. Un pointage ne la ferme pas. Tant qu'elle est ouverte, **toute personne qui utilise le même navigateur** peut ouvrir les écrans de la propriétaire. Sur un poste partagé : cliquer **Se déconnecter** avant de le laisser, ou ouvrir le pointage dans un autre profil du navigateur (ou un autre navigateur), sans jamais s'y connecter.

Changer le mot de passe : refaire l'une ou l'autre. Mot de passe oublié : refaire la commande, ou remplacer le haché de `.env` puis redémarrer.

**Plan B de la démo, connexion désactivée :** `docker compose -f compose.yaml -f compose.secours.yaml up -d --build atelier` (ou `demarrer.ps1 -Secours`). Une semaine fictive à part s'ouvre, le 15 janvier 2027 à 9 h, dans une base SQLite : ce plan marche même si PostgreSQL ne démarre pas ; pour en sortir, relancer la commande habituelle. Hors Docker : `ATELIER_DEMO_NOW` et `$env:ATELIER_AUTH = "desactivee"` avant `uvicorn`. Chaque écran affiche alors « Connexion désactivée (mode démo) » et s'ouvre sans mot de passe ; le démarrage est noté au journal. Sans `ATELIER_DEMO_NOW`, ou avec une autre valeur que `active` ou `desactivee`, l'atelier **refuse de démarrer** et l'explique dans `docker compose logs atelier`. Ne pas mettre cette ligne dans `.env` : l'atelier réel refuserait de démarrer.

**Toujours lancer l'atelier tel que prévu** (`docker compose`, ou `uvicorn` sans `--host`) : un lancement à la main avec `--host 0.0.0.0` l'ouvrirait au réseau local, ce que l'atelier ne peut pas détecter. Une personne du réseau, avec un outil adapté, pourrait alors créer le mot de passe avant la propriétaire.

## 5. En cas de problème

| Ce qu'on voit | Que faire |
|---|---|
| `docker` n'est pas reconnu, ou « Cannot connect to the Docker daemon » | Lancer Docker Desktop et attendre « Engine running ». |
| « port is already allocated » ou « ports are not available » | Un autre programme utilise le port 8000 ou 8081 (par exemple un autre serveur de l'atelier lancé à la main) : le fermer, ou redémarrer le poste. Si c'est le port 5433 (la base), en choisir un autre dans `.env`, par exemple `ATELIER_DB_PORT=5434`, puis `docker compose up -d`. |
| La clé est dans `.env` mais « aucune clé API » s'affiche | Vérifier que le fichier ne s'appelle pas `.env.txt` (voir l'étape 3 de l'installation), puis `docker compose up -d`. |
| « L'agent n'est pas configuré : aucune clé API. » | Docker n'a pas reçu la clé : démarrer avec `tools/docker/demarrer.ps1` (étape 2), puis « Réessayer l'agent » dans le chat. Hors Docker, l'atelier lit seul la clé du compte Windows ; s'il affiche quand même ce message, il a été lancé avec la variable vide, exprès (essai sans agent). |
| `env_file`, `required` ou `!override` refusé au démarrage | Docker Compose trop ancien : mettre à jour Docker Desktop. |
| Le stock de la boutique factice affiche 0 alors que l'ordre est « terminé » | Normal après un redémarrage : la boutique factice a tout oublié, l'envoi a bien eu lieu. Refaire un ordre pour revoir l'entrée en stock. |
| L'atelier redémarre sans fin, et ses messages parlent de `password authentication failed` | `ATELIER_DB_PASSWORD` a changé après le premier démarrage : remettre l'ancienne valeur dans `.env`. |
| La page ne s'ouvre pas juste après le démarrage | Attendre quelques secondes, une à deux minutes la première fois ; `docker compose ps` doit montrer l'atelier `healthy`. |
| « L'agent est injoignable », « la clé API est refusée » ou « le crédit est épuisé » | Vérifier internet, la clé ou le solde du crédit API, puis « Réessayer l'agent ». En attendant, les formulaires et **Planifier** marchent sans agent. |
| « La boutique ne répond pas » | `docker compose ps` : la boutique doit être `running`. Sinon `docker compose up -d`. |
| « L'atelier n'est pas encore prêt » au pointage ou au grand écran | La propriétaire crée d'abord son mot de passe sur http://localhost:8000 (§4 ter). |
| « Mot de passe à créer sur le poste de l'atelier » | La page est ouverte depuis un autre appareil ou une autre adresse : ouvrir http://localhost:8000 sur le poste de l'atelier. |
| « Connexion refusée » à la connexion | Mot de passe faux (la réponse prend exprès 2 secondes). Mot de passe perdu : le redéfinir (§4 ter). |
| L'atelier ne démarre pas, `docker compose logs atelier` parle de `ATELIER_AUTH` | Retirer `ATELIER_AUTH=desactivee` de `.env`, ou corriger la valeur (`active` ou `desactivee`, sans accent). |
| Autre chose | `docker compose logs atelier` et envoyer les dernières lignes à la porteuse du projet. |

## 6. Vérifier l'agent (facultatif)

L'eval rejoue 31 situations fictives et note les réponses de l'agent. Elle se lance hors Docker, avec Python 3.12, dans le dossier du projet (mêmes commandes en PowerShell) :

    pip install -e ".[dev]"
    python -m tools.eval --a-blanc

`--a-blanc` vérifie les cas sans appeler le modèle. L'eval réelle consomme du crédit API ; elle lit la clé dans `ANTHROPIC_API_KEY`, pas dans `.env`, et peut se comparer à un rapport précédent :

    python -m tools.eval --nom essai --comparer docs/eval/lot-agent.json

Le rapport s'écrit dans `docs/eval/`. Verdicts et options : `tools/eval/README.md`.
