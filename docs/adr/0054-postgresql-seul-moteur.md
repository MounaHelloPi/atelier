# ADR 0054 : PostgreSQL est le seul moteur de base

- **Statut :** Accepté
- **Date :** 2026-12-24
- **Remplace en partie :** ADR 0048 (SQLite pour les tests, l'essai sans Docker, et la commande de reprise), ADR 0052 (« SQLite reste »)

## Contexte
L'atelier marchait sur deux moteurs : PostgreSQL dans Docker, SQLite pour les tests, les outils et l'essai sans Docker. La porteuse du projet a demandé le 24 décembre 2026 de raisonner sur l'application finale : la seule différence pendant la démo est l'affichage du compteur de l'assistant.

## Décision
- **PostgreSQL partout** : l'atelier, les tests, la CI, l'eval et la simulation en ligne. Une adresse d'un autre moteur est refusée au démarrage.
- **Une seule base par défaut**, celle de l'atelier de Docker vue du poste (port 5433). Une commande lancée hors de Docker agit donc sur le même atelier. Avant, elle écrivait sans le dire dans un fichier SQLite à part.
- **Les tests** créent et effacent leurs propres bases sur ce serveur, ou sur celui de `ATELIER_TEST_DATABASE_URL`. Ils ne touchent jamais la base de l'atelier. Sans serveur, ils s'arrêtent avec la commande à lancer.
- **Les outils** qui travaillaient en mémoire (eval, simulation en ligne) utilisent une base jetable, effacée à la fin.
- **La reprise d'une ancienne base SQLite est retirée.** Elle demandait de garder tout le code SQLite, pour des données fictives saisies avant le 24 décembre 2026.
- **Les noms propres à la démo sortent du code** : `atelier.demo` devient `atelier.starting_data`, `ATELIER_DEMO_SKUS` devient `ATELIER_SHOP_SKUS`. Le réglage « Mode démo » du compteur reste.

## Alternatives rejetées
- **Garder SQLite pour des tests plus rapides :** deux comportements à entretenir (types, verrous, numéros), et des tests qui ne disent rien de la vraie base.
- **Garder la commande de reprise :** elle impose SQLite dans les migrations à venir.

## Conséquences
- Lancer les tests ou l'eval demande Docker, ou un serveur PostgreSQL : `docker compose up -d postgres`.
- Le volume Docker `atelier-donnees` (ancienne base SQLite) n'est plus utilisé ni effacé. La commande de reprise reste dans l'historique du dépôt, avant cette décision.
- Les anciennes migrations perdent leurs lignes propres à SQLite. Sur PostgreSQL, elles font exactement la même chose qu'avant.
- Si le mot de passe ou le port de la base change dans `.env`, `DATABASE_URL` doit suivre pour les commandes hors de Docker.
