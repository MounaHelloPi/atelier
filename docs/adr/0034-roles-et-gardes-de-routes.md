# ADR 0034 : Rôles et gardes de routes

- **Statut :** Proposé
- **Date :** 2026-12-21
- **Complète :** ADR 0015 (pointage par code), ADR 0017 (démo locale), ADR 0025 (chat), ADR 0027 (htmx), ADR 0030 (mode démo)
- **Lève l'écart :** `docs/CHOIX.md` §5 (authentification absente), `docs/A-FAIRE.md` point 4

## Contexte
Aujourd'hui tout écran est ouvert à qui utilise le poste, et les actions de la propriétaire sont tracées avec l'acteur fixe `"owner"` (`src/atelier/web_orders.py`). Rien n'empêche une ouvrière de valider un plan ou de corriger des heures, ce qui contredit « la propriétaire décide ». L'application compte 69 routes déclarées (26 GET, 43 POST), plus `/static` et les 4 routes de documentation que FastAPI ajoute seul (`/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`). Inventaire complet : `docs/planification.md`, étape 5.

Décisions déjà prises par la porteuse du projet (21 décembre 2026) : deux rôles, propriétaire (mot de passe, accès à tout) et ouvrière (pointage avec son code seulement) ; le grand écran reste affiché sans connexion sur le poste ; des gardes, sous forme de dépendances FastAPI, sur les routes.

Ce qui est déjà installé : `fastapi` et `starlette` (le `SessionMiddleware` de Starlette demande `itsdangerous`, **absent** de `constraints.txt`), `python-multipart` n'est pas figé non plus. La bibliothèque standard fournit `hashlib.scrypt`, `hmac` et `secrets`.

## Décision
Chaque point donne les options et la recommandation. Les recommandations sont proposées, pas validées.

### 1. Rôles
- **Propriétaire :** accès à tout, après connexion par mot de passe.
- **Ouvrière :** aucune session. Elle tape son code au pointage (ADR 0015) ; le code reste un identifiant, pas un secret, et n'ouvre aucun autre écran.
- **Public (poste) :** `/pointage` (GET, POST), `/grand-ecran`, `/connexion` (GET, POST), `/health`, `/static`.
- **L'agent n'a jamais de rôle.** Il n'appelle pas les routes HTTP : il appelle des fonctions du backend, à l'intérieur d'une requête déjà gardée de la propriétaire (`/chat`, cartes). Aucun jeton, aucun compte ne lui est donné.

### 2. Garde par défaut
- A. Garde ajoutée route par route (`Depends(require_owner)`) : simple, mais une route oubliée est ouverte.
- B. **Tout refusé sauf liste blanche** (recommandé) : une dépendance globale de l'application exige la propriétaire ; les routes publiques sont marquées explicitement (`public=True` dans une petite fonction d'enregistrement, ou une liste nommée dans un seul module). Un oubli ferme une route au lieu de l'ouvrir.
- Les routes de documentation automatique sont coupées (`docs_url=None`, `redoc_url=None`, `openapi_url=None`) : personne ne s'en sert dans l'atelier.
- Refus : une page demandée sans session renvoie vers `/connexion?suite=…` (adresse locale seulement, jamais une adresse extérieure) ; un appel htmx reçoit `401` avec l'en-tête `HX-Redirect` ; un formulaire POST sans session reçoit `401`, sans rien enregistrer.

### 3. Test qui parcourt toutes les routes
- **Recommandé :** un test parcourt `app.routes` et échoue si une route n'est ni gardée ni dans la liste blanche, ou si la liste blanche contient une route qui n'existe plus. Un second test appelle chaque route non publique sans session et vérifie le refus (303 ou 401), sans effet en base.
- Rejeté : une liste de routes écrite à la main dans le test, qui vieillit sans prévenir.

### 4. Mot de passe de la propriétaire
- Haché avec `hashlib.scrypt` (sel aléatoire de 16 octets, paramètres `n=2**14, r=8, p=1`, stockés avec le haché), comparaison par `hmac.compare_digest`. **Aucune dépendance nouvelle.**
- Origine, options :
  - A. Variable d'environnement `ATELIER_OWNER_PASSWORD_HASH` (haché seulement), produite par une commande `python -m atelier.auth hacher`.
  - B. Création au premier lancement : tant qu'aucun mot de passe n'existe, toute page renvoie vers `/premier-lancement`, accessible seulement depuis `127.0.0.1`, qui l'enregistre haché en base.
  - **Recommandé : B, avec A en priorité si la variable est définie.** B évite de manipuler un haché dans `.env` ; A sert à Docker et à la démo.
- Jamais en clair dans le dépôt, les journaux, les messages d'erreur ni `.env.example` (qui donne seulement le nom de la variable, vide).
- Mot de passe oublié : commande locale `python -m atelier.auth reinitialiser`, tracée au journal.
- Longueur minimale : 10 caractères ; pas d'autre règle de composition.

### 5. Session
- A. `SessionMiddleware` de Starlette : demande `itsdangerous`, dépendance nouvelle ; le cookie contient les données, une déconnexion ne l'invalide pas côté serveur.
- B. Cookie signé à la main avec `hmac` : pas de dépendance, mais même limite pour la déconnexion.
- C. **Recommandé : session côté serveur.** Jeton aléatoire `secrets.token_urlsafe(32)` dans le cookie ; seule son empreinte SHA-256 est gardée en base (table `owner_session` : empreinte, création, expiration, fin). Pas de clé de signature à gérer, déconnexion réelle, aucune dépendance. Une migration Alembic.
- Cookie `atelier_session` : `HttpOnly`, `SameSite=Strict`, `Path=/`, `Secure` réglable (`ATELIER_COOKIE_SECURE`, faux en local sur `127.0.0.1`, vrai obligatoire avant tout hébergement).
- Durée : 12 heures (une journée d'atelier), réglable (`ATELIER_SESSION_HOURS`), sans prolongation automatique. Nouveau jeton à chaque connexion.
- Déconnexion : bouton dans le menu, `POST /deconnexion`, qui clôt la session en base et efface le cookie.

### 6. CSRF
- `SameSite=Strict` bloque déjà l'envoi du cookie depuis un autre site. **En plus (recommandé)** : jeton CSRF lié à la session, mis dans un champ caché de chaque formulaire (macro Jinja commune) et envoyé par htmx dans l'en-tête `X-CSRF-Token` (`hx-headers` sur `<body>`). Vérifié par la même dépendance que la garde, pour tout POST de la propriétaire.
- Formulaires publics : `/connexion` porte un jeton lié à un cookie temporaire ; `/pointage` vérifie l'en-tête `Origin` (même hôte), car il n'a pas de session.
- Les formulaires continuent de marcher sans JavaScript (ADR 0027).

### 7. Limitation des essais de connexion
- **Recommandé :** 5 échecs en 15 minutes bloquent la connexion 15 minutes, compteur en base (survit à un redémarrage), réglable. Pas de blocage par adresse IP (un seul poste, `127.0.0.1`). Le message reste neutre (« Mot de passe incorrect » ou « Trop d'essais, réessaie dans 15 minutes »).
- Même limitation au pointage pour les codes inconnus (10 en 5 minutes, puis attente d'une minute), sans désigner d'ouvrière.

### 8. Journal
- Événements en ajout seul (ADR 0016) : `owner_login`, `owner_login_failed`, `owner_login_locked`, `owner_logout`, `access_denied` (méthode et chemin, sans paramètres de requête ni corps), `owner_password_set`, `owner_password_reset`.
- Jamais de mot de passe, de haché, de jeton de session ou de jeton CSRF au journal. Les actions de la propriétaire gardent l'acteur `"owner"` (un seul compte), désormais réellement authentifié.

### 9. Chat et cartes
- `/chat`, `/chat/reessayer`, `/chat/cartes/{id}/confirmer`, `/chat/cartes/{id}/refuser` : propriétaire seulement. La confirmation d'une carte revérifie la session (ADR 0025 inchangé).

### 10. Mode démo
- A. Connexion désactivée en mode démo : rien de fragile pendant la démo, mais la démo ne montre pas les rôles, et un réglage oublié ouvrirait tout.
- B. Connexion toujours active : la démo est fidèle, mais un mot de passe oublié ou un cookie expiré arrête la démo.
- C. **Recommandé : connexion active par défaut, partout, y compris en mode démo.** Pour la démo, `ATELIER_OWNER_PASSWORD_HASH` est fixé à l'avance dans l'environnement de démo (jamais dans le dépôt), et la session dure 12 heures : une seule connexion au début. Réglage explicite `ATELIER_AUTH=desactivee`, refusé au démarrage si `ATELIER_DEMO_NOW` n'est pas défini ou si l'application n'écoute pas sur `127.0.0.1` ; un bandeau « Connexion désactivée » s'affiche alors sur chaque écran et le démarrage est tracé au journal.
- **Valeur par défaut : `ATELIER_AUTH=active`.**
- Risque : si le mot de passe de démo est perdu, la démo bloque ; plan B dans `docs/demo.md` : relancer avec `ATELIER_AUTH=desactivee` (mode démo seulement). Risque inverse : le réglage `desactivee` copié hors démo, couvert par le refus au démarrage.

### 11. Écran de connexion
- `/connexion` : un seul champ (mot de passe), textes en français dans `locales/fr.json`, aucun texte en dur ; même style que le reste (ADR 0032). Ni chat ni menu, comme le pointage.
- Le pointage et le grand écran n'ont pas de lien vers la connexion (`docs/CHOIX.md` §16) ; l'accueil y renvoie de lui-même.

### 12. Inchangé et hors périmètre
- Ports liés à `127.0.0.1` inchangés (décision du 13 décembre 2026).
- Protection du journal sur PostgreSQL : hors périmètre (`docs/A-FAIRE.md` point 5).
- Pas de compte par ouvrière, pas de rôle « responsable d'atelier » (idée dans `docs/planification.md`, la SPEC ne le connaît pas).

## Alternatives rejetées
- **Authentification par un proxy devant l'application :** un logiciel de plus sur le poste, et les gardes ne seraient pas testées par `pytest`.
- **Bibliothèque d'authentification (fastapi-users, authlib) :** plusieurs dépendances pour un seul compte.
- **bcrypt ou argon2 :** dépendance compilée ; `scrypt` de la bibliothèque standard suffit.
- **Mot de passe pour chaque ouvrière :** contraire à l'ADR 0015 et à l'ambiance de l'atelier.
- **Jeton dans `localStorage` :** lisible par un script ; le cookie `HttpOnly` ne l'est pas.

## Conséquences
- Une migration (sessions, compteur d'essais, mot de passe en base).
- Tous les tests qui appellent un écran de la propriétaire passent par une session de test (fixture), sans changer ce qu'ils vérifient.
- Chaque formulaire et le gabarit de base reçoivent le jeton CSRF : beaucoup de gabarits touchés, d'où des tâches séparées.
- Le mode démo et `docs/installation.md` gagnent une étape : fixer le mot de passe.
- `docs/CHOIX.md` §5 et `docs/A-FAIRE.md` point 4 sont mis à jour à la fusion de la dernière tâche.
- Avant hébergement : `ATELIER_COOKIE_SECURE=vrai` et HTTPS obligatoires (ADR 0017).
