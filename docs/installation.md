# Installer et essayer la démo locale

Pour la propriétaire de l'atelier : installer l'atelier sur son poste et essayer le parcours simple, de l'ordre de fabrication à l'entrée en stock à la boutique. Données fictives uniquement. Décision : ADR 0017.

La démo lance deux programmes : **l'atelier** (http://localhost:8000) et **une boutique factice** (http://localhost:8081) qui joue le rôle de la vraie boutique. Rien n'est envoyé à la vraie boutique.

Les deux ne s'ouvrent **que sur ce poste** : ni tablette ni autre ordinateur ne peut s'y connecter (ports liés à `127.0.0.1`), car la connexion de la propriétaire est une version allégée, pas prête pour un réseau (ADR 0034). Les écrans de la propriétaire demandent son mot de passe (§4 ter) ; le pointage et le grand écran restent ouverts sans connexion. Pour la démo, le pointage et le grand écran s'essaient donc dans d'autres onglets du même navigateur.

## 1. Une seule fois : installer

1. Installer **Docker Desktop** (https://www.docker.com/products/docker-desktop/), version récente (Docker Compose 2.24 ou plus : `docker compose version` l'affiche), et le lancer. Attendre que la baleine, en bas de l'écran, indique « Engine running ».
2. Récupérer le dossier du projet (copie fournie, ou `git clone`).
3. *Facultatif :* pour écrire à l'agent en texte libre, créer dans le dossier du projet un fichier nommé `.env` contenant une seule ligne :

       ANTHROPIC_API_KEY=la-clé-fournie

   Sous Windows, le Bloc-notes ajoute souvent `.txt` sans le montrer : à l'enregistrement, choisir « Type : Tous les fichiers » et vérifier que le nom est exactement `.env`, sinon la clé est ignorée sans message.

   Autre possibilité, la plus simple : enregistrer la clé dans les variables d'environnement du compte Windows, sous le nom `ANTHROPIC_API_KEY`. Il n'y a alors aucun fichier à créer : l'atelier la retrouve seul, et pour Docker, démarrer avec `tools/docker/demarrer.ps1` (étape 2).

   Ce fichier reste sur le poste : il n'est jamais envoyé dans le dépôt ni dans l'image. Sans lui, tout fonctionne par formulaire, plan compris ; seul le texte libre, dans l'assistant, demande l'agent.

## 2. Démarrer

Ouvrir un terminal (PowerShell sous Windows) dans le dossier du projet, puis :

    docker compose up -d --build

Si la clé est enregistrée dans Windows, démarrer plutôt avec ce script, qui la transmet à Docker (ajouter `-Demo` pour ouvrir la semaine de démo, `-Secours` pour le plan B du §4 ter) :

    powershell -ExecutionPolicy Bypass -File tools/docker/demarrer.ps1

La première fois, compter quelques minutes. Ensuite, définir le mot de passe de la propriétaire (§4 ter) si ce n'est pas fait, puis ouvrir http://localhost:8000 dans le navigateur et se connecter. Sans mot de passe défini, chaque page affiche la commande à lancer.

**Toujours ouvrir http://localhost:8000**, jamais http://127.0.0.1:8000 : pour le navigateur ce sont deux adresses différentes, et un formulaire ouvert par l'une et envoyé vers l'autre est refusé (403, « Envoi refusé ») : l'atelier compare l'origine de chaque envoi (`Origin`, sinon `Referer`) à l'adresse demandée, nom et port (schéma http ou https, casse ignorée) (ADR 0034 point 5, tâche 6.3).

La base de l'atelier est gardée entre deux démarrages (volume Docker `atelier-donnees`). La boutique factice, elle, **oublie tout à chaque démarrage** (redémarrage du poste, `docker compose up -d --build`, plantage) : c'est voulu, mais l'atelier, lui, se souvient de ses envois.

## 3. Essayer le parcours simple

Le menu, à gauche (derrière un bouton sur un écran étroit), a cinq entrées : **Accueil**, **À faire**, **Planifier**, **Assistant** et **Plus**. Un atelier neuf s'ouvre sur « Votre atelier est vide » : **Commencer** mène à la première étape. Pour voir d'abord un atelier déjà rempli : **Voir d'abord la démo** (§4 bis).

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
- **Repartir de zéro** (efface toute la base de la démo, sans retour possible) : `docker compose down -v`.

## 4 bis. Mode démo : une semaine déjà remplie

**Depuis l'écran (ADR 0044) :** « Plus », « Paramètres », « Passer en mode démo ». La base de démo est un fichier à part, à côté de la vôtre ; le mot de passe est le même. La première ouverture prend une demi-minute. « Revenir à mon atelier » n'efface rien. « Remettre la démo à zéro » recommence la semaine.

**Ou dès le démarrage :** cette commande ouvre l'atelier directement en mode démo. On en sort de la même façon, par « Revenir à mon atelier ».

    docker compose -f compose.yaml -f compose.demo.yaml up -d --build

L'atelier s'ouvre le vendredi 15 janvier 2027 à 9 h, avec une semaine de travail fictive derrière lui : ordres livrés, retouche à prévoir, coupe en attente de matière, brodeuse absente, ordre prêt à lancer. Un bandeau « Mode démo » le rappelle sur chaque écran, avec le lien « Revenir à mon atelier ». Tout fonctionne comme d'habitude ; la boutique est simulée dans l'atelier, donc rien n'apparaît sur http://localhost:8081.

Cette base est à part : la base habituelle n'est pas touchée.

Pour présenter la démo du 15 janvier 2027, la répéter ou en tourner la vidéo de secours : déroulé pas à pas dans `docs/demo.md`.

- **Revenir à l'atelier réel :** « Revenir à mon atelier », en haut de l'écran ou dans « Paramètres ». Lancé par la commande ci-dessus, l'atelier se rouvre en mode démo à chaque redémarrage du poste : pour le travail de tous les jours, le lancer par `docker compose up -d`.
- **Recommencer la semaine de démo au début :** « Paramètres », « Remettre la démo à zéro ». Ne pas utiliser `docker compose down -v` : il efface **la base habituelle**.

Sans Docker, en PowerShell, sur une base neuve :

    $env:DATABASE_URL = "sqlite:///demo.db"; $env:ATELIER_DEMO_NOW = "2027-01-15T09:00"
    alembic upgrade head
    python -m atelier.demo
    python -m atelier.auth definir-mot-de-passe
    uvicorn --factory atelier.main:create_app

## 4 ter. Mot de passe de la propriétaire

Le mot de passe fait au moins 10 caractères. Il n'est jamais écrit en clair, ni dans le dépôt ni dans `.env` : seulement son haché. Deux façons de le poser ; la seconde gagne si les deux existent.

**1. Dans la base, par une commande** (saisie masquée, deux fois ; la relancer remplace l'ancien et ferme les sessions ouvertes) :

    python -m atelier.auth definir-mot-de-passe

Dans Docker, la même commande dans le conteneur, l'atelier démarré :

    docker compose exec atelier python -m atelier.auth definir-mot-de-passe

Le mode démo utilise le même mot de passe ; le remettre à zéro ne l'efface pas.

**2. Dans `.env`** : le mot de passe survit même à un effacement de la base. Produire le haché (saisie masquée, deux fois ; s'affiche sur une ligne qui commence par `scrypt:`) :

    python -m atelier.auth hacher

puis l'ajouter dans `.env`, à côté de la clé de l'agent, **sans guillemets ni espace** :

    ATELIER_OWNER_PASSWORD_HASH=scrypt:32768:8:1:...

Le haché ne contient jamais `$` : Docker Compose le lit tel quel, sans échappement (vérifié par un test et par `docker compose config`). Après une modification de `.env`, relancer la commande de démarrage (`docker compose up -d`, ou celle du mode démo). Un haché mal copié donne, sur chaque page, « ATELIER_OWNER_PASSWORD_HASH n'est pas un haché valable » : le refaire.

**Fin de session :** la session se ferme après 15 minutes sans action de la propriétaire, et au plus tard 8 heures après la connexion ; un formulaire commencé puis laissé plus de 15 minutes est à ressaisir. Un pointage ne la ferme pas. Tant qu'elle est ouverte, **toute personne qui utilise le même navigateur** peut ouvrir les écrans de la propriétaire. Sur un poste partagé : cliquer **Se déconnecter** avant de le laisser, ou ouvrir le pointage dans un autre profil du navigateur (ou un autre navigateur), sans jamais s'y connecter.

Changer le mot de passe : refaire l'une ou l'autre. Mot de passe oublié : refaire la commande, ou remplacer le haché de `.env` puis redémarrer.

**Plan B de la démo, connexion désactivée :** `docker compose -f compose.yaml -f compose.secours.yaml up -d --build` (ou `demarrer.ps1 -Secours`). Une semaine de démo à part s'ouvre, en mode fixe ; pour en sortir, relancer la commande habituelle. Hors Docker : `ATELIER_DEMO_NOW` et `$env:ATELIER_AUTH = "desactivee"` avant `uvicorn`. Chaque écran affiche alors « Connexion désactivée (mode démo) » et s'ouvre sans mot de passe ; le démarrage est noté au journal. Sans `ATELIER_DEMO_NOW`, ou avec une autre valeur que `active` ou `desactivee`, l'atelier **refuse de démarrer** et l'explique dans `docker compose logs atelier`. Ne pas mettre cette ligne dans `.env` : l'atelier réel refuserait de démarrer.

**Toujours lancer l'atelier tel que prévu** (`docker compose`, ou `uvicorn` sans `--host`) : un lancement à la main avec `--host 0.0.0.0` l'ouvrirait au réseau local, ce que l'atelier ne peut pas détecter.

## 5. En cas de problème

| Ce qu'on voit | Que faire |
|---|---|
| `docker` n'est pas reconnu, ou « Cannot connect to the Docker daemon » | Lancer Docker Desktop et attendre « Engine running ». |
| « port is already allocated » ou « ports are not available » | Un autre programme utilise le port 8000 ou 8081 (par exemple un autre serveur de l'atelier lancé à la main) : le fermer, ou redémarrer le poste. |
| La clé est dans `.env` mais « aucune clé API » s'affiche | Vérifier que le fichier ne s'appelle pas `.env.txt` (voir l'étape 3 de l'installation), puis `docker compose up -d`. |
| « L'agent n'est pas configuré : aucune clé API. » | Docker n'a pas reçu la clé : démarrer avec `tools/docker/demarrer.ps1` (étape 2), puis « Réessayer l'agent » dans le chat. Hors Docker, l'atelier lit seul la clé du compte Windows ; s'il affiche quand même ce message, il a été lancé avec la variable vide, exprès (essai sans agent). |
| `env_file` ou `required` refusé au démarrage | Docker Compose trop ancien : mettre à jour Docker Desktop. |
| Le stock de la boutique factice affiche 0 alors que l'ordre est « terminé » | Normal après un redémarrage : la boutique factice a tout oublié, l'envoi a bien eu lieu. Refaire un ordre pour revoir l'entrée en stock. |
| La page ne s'ouvre pas juste après le démarrage | Attendre quelques secondes ; `docker compose ps` doit montrer l'atelier `healthy`. |
| « L'agent est injoignable », « la clé API est refusée » ou « le crédit est épuisé » | Vérifier internet, la clé ou le solde du crédit API, puis « Réessayer l'agent ». En attendant, les formulaires et **Planifier** marchent sans agent. |
| « La boutique ne répond pas » | `docker compose ps` : la boutique doit être `running`. Sinon `docker compose up -d`. |
| « Aucun mot de passe de la propriétaire n'est défini » | Définir le mot de passe (§4 ter), puis recharger la page. |
| « Connexion refusée » à la connexion | Mot de passe faux (la réponse prend exprès 2 secondes). Mot de passe perdu : le redéfinir (§4 ter). |
| L'atelier ne démarre pas, `docker compose logs atelier` parle de `ATELIER_AUTH` | Retirer `ATELIER_AUTH=desactivee` de `.env` hors mode démo, ou corriger la valeur (`active` ou `desactivee`, sans accent). |
| Autre chose | `docker compose logs atelier` et envoyer les dernières lignes à la porteuse du projet. |

## 6. Vérifier l'agent (facultatif)

L'eval rejoue 31 situations fictives et note les réponses de l'agent. Elle se lance hors Docker, avec Python 3.12, dans le dossier du projet (mêmes commandes en PowerShell) :

    pip install -e ".[dev]"
    python -m tools.eval --a-blanc

`--a-blanc` vérifie les cas sans appeler le modèle. L'eval réelle consomme du crédit API ; elle lit la clé dans `ANTHROPIC_API_KEY`, pas dans `.env`, et peut se comparer à un rapport précédent :

    python -m tools.eval --nom essai --comparer docs/eval/lot-agent.json

Le rapport s'écrit dans `docs/eval/`. Verdicts et options : `tools/eval/README.md`.
