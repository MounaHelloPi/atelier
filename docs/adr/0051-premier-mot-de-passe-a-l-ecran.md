# ADR 0051 : La propriétaire crée son mot de passe à l'écran, à la première connexion

- **Statut :** Proposé
- **Date :** 2026-12-24
- **Remplace en partie :** ADR 0034 point 3 (sans mot de passe : 503 et une commande à lancer) et son alternative rejetée « écran web de premier lancement »
- **Complète :** ADR 0040 (fin de session), ADR 0048 (PostgreSQL dans Docker)

## Contexte
Le premier mot de passe se posait par une commande. Lancée hors de Docker, elle écrit dans une autre base que celle de l'atelier : la page reste bloquée, sans explication. La porteuse du projet a demandé un écran (24 décembre 2026).

L'ADR 0034 avait écarté cet écran, car derrière la passerelle Docker l'adresse vue n'est pas `127.0.0.1`. L'adresse privée de la passerelle, jointe à l'adresse tapée dans le navigateur (`localhost`), donne un contrôle suffisant pour un poste local.

## Décision
- **Sans mot de passe**, toute page mène à `/premiere-connexion` : le mot de passe, le même une seconde fois, puis l'accueil, déjà connectée. Le pointage et le grand écran aussi : la porteuse du projet ne veut voir ni message technique ni commande à l'écran. Ils redeviennent publics dès que le mot de passe existe.
- **Une seule fois.** Dès qu'un mot de passe existe (base ou `ATELIER_OWNER_PASSWORD_HASH`), l'écran renvoie à la connexion et ne remplace rien. Deux envois simultanés écrivent la même ligne (`id = 1`) : la base n'en garde qu'un. Le second envoi d'un double clic devient une connexion ordinaire, avec son délai de 2 secondes si le mot de passe diffère.
- **Sur le poste de l'atelier seulement** : adresse `localhost`, `127.0.0.1` ou `[::1]`, visiteur d'adresse locale ou privée, aucun en-tête de relais (`Forwarded`, `X-Forwarded-For`). Sinon 403, avec l'adresse à ouvrir.
- Mêmes règles qu'avant : 10 caractères au moins, même haché, contrôle d'origine, journal (`owner_password_set`, puis `owner_login`).
- **La commande reste**, pour un mot de passe oublié ou un changement.

## Risque restant
Avant la création, la première personne qui ouvre l'atelier **sur ce poste** choisit le mot de passe. Remède : le créer dès l'installation ; en cas de doute, la commande le remplace et ferme les sessions.

L'en-tête `Host` se falsifie avec un outil. La vraie barrière contre le réseau est le port lié à `127.0.0.1` dans `compose.yaml` : lancé à la main avec `--host 0.0.0.0`, l'atelier laisserait une personne outillée du réseau local créer le mot de passe avant la propriétaire. Avant tout hébergement (étape 6 bis) : code d'installation, ou `ATELIER_OWNER_PASSWORD_HASH` obligatoire.

## Alternatives rejetées
- **Code d'installation dans `.env`** : protège mieux, mais remet un fichier à modifier avant la première connexion, ce que cet écran supprime. À reprendre avant un hébergement.
- **Mot de passe provisoire affiché dans les journaux de Docker** : encore une commande à lancer.
- **Garder la commande seule** : c'est là que la porteuse du projet a été bloquée.

## Conséquences
- Aucune migration, aucune dépendance.
- Effacer la base rouvre l'écran de création, sauf si le haché est dans `.env`.
