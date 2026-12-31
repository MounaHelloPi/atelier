# ADR 0034 : Rôles et gardes de routes (version allégée avant la démo)

- **Statut :** Accepté (21 décembre 2026, tâche 6.4) ; durée de session remplacée par 0040, point 7 par 0052
- **Date :** 2026-12-21
- **Complète :** ADR 0015 (pointage par code), ADR 0017 (démo locale), ADR 0025 (chat), ADR 0027 (htmx), ADR 0030 (mode démo)
- **Lève l'écart :** `docs/CHOIX.md` §5 (authentification absente), `docs/A-FAIRE.md` point 4
- **Complété par :** ADR 0044 (mode choisi à l'écran, deux bases), ADR 0051 (premier mot de passe créé à l'écran, remplace en partie le point 3)
- **Remplacé en partie par :** ADR 0052 (point 7 : la connexion ne se coupe plus)

## Contexte
Aujourd'hui tout écran est ouvert à qui utilise le poste, et les actions de la propriétaire sont tracées avec l'acteur fixe `"owner"` (`src/atelier/web_orders.py`). Rien n'empêche une ouvrière de valider un plan ou de corriger des heures, ce qui contredit « la propriétaire décide ». L'application compte 69 routes déclarées (26 GET, 43 POST), plus `/static` et les 4 routes de documentation que FastAPI ajoute seul. Inventaire complet : `docs/planification.md`, étape 6.

Décisions de la porteuse du projet (21 décembre 2026) : deux rôles ; gardes sous forme de dépendances FastAPI ; une gestion des rôles **simple, faite avant la démo du 15 janvier 2027**. Cette décision remplace celle du 5 décembre 2026 (« pas d'authentification avant la démo locale »). Ce qui n'est pas indispensable à la démo est reporté à l'étape 6 bis (`docs/planification.md`).

La bibliothèque standard fournit `hashlib.scrypt`, `hmac` et `secrets` : **aucune dépendance nouvelle.**

## Décision

### 1. Deux rôles
- **Propriétaire :** accès à tout, après connexion par mot de passe. Un seul compte.
- **Ouvrière :** pointage seulement. Elle tape son code (ADR 0015) ; le code reste un identifiant, pas un secret, et n'ouvre aucun autre écran.
- **L'agent n'a jamais de rôle.** Il appelle des fonctions du backend à l'intérieur d'une requête déjà gardée de la propriétaire ; aucun jeton ni compte ne lui est donné.

### 2. Garde par défaut : tout refusé sauf liste blanche
- Une dépendance globale exige la propriétaire. Liste blanche nommée dans un seul module, par couple (méthode, chemin) : `GET POST /pointage`, `GET /grand-ecran`, `GET POST /connexion`, `GET /health`, plus le montage `/static`. Une route ajoutée sur un chemin public avec une autre méthode reste gardée. Un oubli ferme une route au lieu de l'ouvrir.
- Documentation automatique coupée (`docs_url=None`, `redoc_url=None`, `openapi_url=None`).
- Refus sans session, GET comme POST : 303 vers `/connexion?suite=…` (adresse locale seulement), avec un message du catalogue (« Connectez-vous pour continuer. ») ; rien n'est enregistré. Exception : une requête htmx (en-tête `HX-Request`) reçoit 401 avec l'en-tête `HX-Redirect: /connexion`, car htmx ne suit pas une redirection 303 comme une page.
- **Test :** il parcourt `app.routes` et échoue si un couple (méthode, chemin) n'est ni gardé ni dans la liste blanche, ou si la liste blanche nomme une route absente. Un second test appelle chaque route non publique sans session et vérifie le refus, sans effet en base.

### 3. Mot de passe de la propriétaire
- `hashlib.scrypt` : sel aléatoire de 16 octets, `n=2**15, r=8, p=1`, `maxmem=64 * 1024 * 1024` explicite (le défaut d'OpenSSL refuse ces paramètres), clé de 64 octets ; paramètres stockés avec le haché au format `scrypt:n:r:p:sel:cle`, sel et clé en base64 url-safe sans remplissage (alphabet sans `:` ni `$`). **Aucun `$`** : Docker Compose interprète `$` dans `.env` et dans `environment`, ce qui tronquerait un haché lu depuis `.env`. Test : un haché écrit dans un `.env` et lu par `docker compose config` reste identique (test sauté si Docker est absent, plus un test sans Docker qui vérifie que le haché ne contient ni `$` ni espace) ; comparaison `hmac.compare_digest`. Longueur minimale : 10 caractères.
- Défini par la commande locale `python -m atelier.auth definir-mot-de-passe` (saisie masquée, deux fois, écrit en base ; la relancer remplace l'ancien et clôt les sessions), ou par la variable `ATELIER_OWNER_PASSWORD_HASH` (haché seulement, produit par `python -m atelier.auth hacher`), prioritaire si elle est définie.
- **Sans mot de passe défini** (et hors `ATELIER_AUTH=desactivee` valable, point 7) : toute route répond 503 sauf `/health`, avec la commande à lancer.
- Jamais en clair dans le dépôt, les journaux, les erreurs ni `.env.example` (nom de variable seul, vide).

### 4. Session et déconnexion
- Session côté serveur : jeton `secrets.token_urlsafe(32)` dans le cookie, seule son empreinte SHA-256 en base (table `owner_session`, une migration Alembic). Nouveau jeton à chaque connexion ; déconnexion réelle (`POST /deconnexion` clôt la session en base et efface le cookie).
- Cookie `atelier_session` : `HttpOnly`, `SameSite=Strict`, `Path=/`. Durée fixe de 12 heures (une journée d'atelier), sans prolongation.
- Rejetés : `SessionMiddleware` de Starlette (dépendance `itsdangerous`, pas de déconnexion réelle) ; cookie signé à la main (même limite).

### 5. Origine des POST (sans jeton CSRF)
- Tout POST, public ou propriétaire, exige `Origin` du même hôte, sinon `Referer` du même hôte. « Même hôte » : `hote:port` de `Origin` (ou de `Referer`, lu seulement si `Origin` est absent) comparé à l'en-tête `Host` reçu, en minuscules ; schéma `http` ou `https`, non comparé pour ne pas dépendre de `X-Forwarded-Proto` ; `X-Forwarded-Host` ignoré ; `Origin`, `Referer` ou `Host` en double : 403. Pas d'autre normalisation : `localhost` et `127.0.0.1` sont deux origines différentes (ouvrir l'atelier par l'une et poster vers l'autre est refusé). Consigne dans `docs/installation.md` : toujours ouvrir http://localhost:8000 ; **sans `Origin` ni `Referer` concordants : 403**, rien enregistré. Avec `SameSite=Strict`, cela suffit pour un poste local. Le client de tests pose un `Origin` du même hôte par une fixture, jamais par un réglage de l'application.
- Le jeton CSRF est reporté (étape 6 bis). Les formulaires continuent de marcher sans JavaScript (ADR 0027).

### 6. Échecs de connexion et journal
- Chaque échec de connexion attend **2 secondes fixes** avant la réponse, message neutre. Pas de compteur ni de verrouillage : personne ne peut bloquer la propriétaire. Le délai progressif est reporté (6 bis).
- Journal en ajout seul (ADR 0016) : `owner_login`, `owner_login_failed`, `owner_logout`, `access_denied` et `post_origin_refused` (méthode et chemin, sans paramètres ni corps ; motif du refus d'origine, jamais la valeur de l'en-tête ; au plus une ligne par minute et par motif et famille de chemin, la suivante porte le nombre de refus supprimés `suppressed`), `owner_password_set`, `auth_disabled_start`. Jamais de mot de passe, de haché ni de jeton.
- Chat et cartes (`/chat`, `/chat/reessayer`, `/chat/cartes/{id}/confirmer`, `/chat/cartes/{id}/refuser`) : propriétaire seulement (ADR 0025 inchangé).

### 7. Mode démo
- **`ATELIER_AUTH=active` par défaut**, partout, mode démo compris. Pour la démo, `ATELIER_OWNER_PASSWORD_HASH` est fixé dans l'environnement de démo (jamais dans le dépôt) : une connexion au début suffit.
- `ATELIER_AUTH=desactivee` accepté **seulement en mode démo** (`ATELIER_DEMO_NOW` défini), sinon le démarrage échoue ; une valeur inconnue échoue aussi. Connexion désactivée : bandeau « Connexion désactivée (mode démo) » sur chaque écran, démarrage tracé (`auth_disabled_start`). C'est le plan B si le mot de passe de démo est perdu.
- **Garantie réseau :** l'application ne peut pas vérifier l'interface (dans Docker, uvicorn écoute sur `0.0.0.0` du conteneur). La garantie vient des fichiers compose, ports liés à `127.0.0.1` (décision du 13 décembre 2026). **Test :** il lit `compose.yaml` et `compose.demo.yaml` et échoue si un port publié n'est pas préfixé `127.0.0.1:`. Un lancement à la main avec `--host 0.0.0.0` n'est pas détecté (documenté dans `docs/installation.md`).

### 8. Écran de connexion
- `/connexion` : un seul champ, textes dans `locales/fr.json`, style de l'ADR 0032, ni chat ni menu.
- **Liens des écrans de poste vers `/` :** aujourd'hui le grand écran affiche « Retour à l'accueil » (`_kiosk_header.html`, `docs/CHOIX.md` §16), qui mènerait une ouvrière vers une page refusée. Décision proposée : le pointage garde **aucun lien de retour** (déjà le cas) ; le bouton du grand écran pointe vers `/connexion` (libellé du catalogue, par exemple « Connexion de la propriétaire »). Aucun lien vers `/` ne reste sur ces deux écrans. **Test :** les pages `/pointage` et `/grand-ecran` ne contiennent aucun `href="/"` ; le grand écran contient un lien vers `/connexion`, le pointage aucun.

### 9. Reporté après la démo (étape 6 bis)
Jeton CSRF, délai progressif des échecs (connexion et pointage), commande `python -m atelier.auth debloquer`, durée de session réglable (`ATELIER_SESSION_HOURS`) et cookie `Secure` réglable (`ATELIER_COOKIE_SECURE`), plusieurs comptes. Tous obligatoires avant un hébergement : rien ne sort de `127.0.0.1` d'ici là.

## Alternatives rejetées
- **Version complète avant la démo** (jeton CSRF, délai progressif, déblocage) : trop de gabarits et de tests touchés à trois semaines de la démo.
- **Rien avant la démo** : la démo montrerait une ouvrière capable de valider un plan.
- **Écran web de premier lancement limité à `127.0.0.1`** : derrière la passerelle Docker, l'adresse vue n'est pas `127.0.0.1`.
- **Proxy d'authentification, bibliothèque (fastapi-users, authlib), bcrypt ou argon2** : dépendances pour un seul compte.
- **Mot de passe par ouvrière :** contraire à l'ADR 0015.

## Conséquences
- Une migration (sessions, mot de passe en base).
- Première installation : une commande de plus (`definir-mot-de-passe`).
- Les tests des écrans de la propriétaire passent par une session de test (fixture).
- `docs/demo.md` gagne une étape « connexion » et dit où poser `ATELIER_AUTH=desactivee` pour le plan B ; la démo est répétée avec la connexion.
- À la fusion de l'étape 6 (pas avant) : une ligne dans « Décisions de la propriétaire » de `CLAUDE.md` remplace la décision du 5 décembre 2026.
- Avant hébergement : étape 6 bis et HTTPS obligatoires (ADR 0017).
