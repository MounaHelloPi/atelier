# ADR 0048 : PostgreSQL dès maintenant, dans un volume Docker

- **Statut :** Accepté ; partiellement remplacé par les ADR 0052 et 0054
- **Date :** 2026-12-24
- **Remplace :** ADR 0002 (SQLite d'abord) ; ADR 0017 et 0024, seulement pour « SQLite jusqu'à la démo »
- **Remplacé en partie par :** ADR 0052 (plus de plan B sur SQLite), ADR 0054 (plus de SQLite)

## Contexte
La base devait rester SQLite jusqu'au 15 janvier 2027. La porteuse du projet a demandé le 24 décembre 2026 de passer à PostgreSQL avec un volume persistant, sans attendre la démo.

## Décision
- `compose.yaml` lance PostgreSQL 17. Ses données sont dans le volume `atelier-postgres`, gardé quand les conteneurs sont recréés ; seul `docker compose down -v` l'efface.
- La base s'ouvre sur le poste seul (`127.0.0.1:5433`, réglable par `ATELIER_DB_PORT`), pour pgAdmin ou DBeaver, à la demande de la porteuse du projet. Jamais sur le réseau. Son mot de passe vient de `ATELIER_DB_PASSWORD` (`atelier` par défaut) et passe à part de l'adresse.
- Pilote : `psycopg` 3, avec ses binaires. Dépendance nouvelle.
- Tri en ordre binaire (`--locale=C`) : le même que SQLite, et le même d'une image à l'autre.
- Le journal en ajout seul a ses déclencheurs sur PostgreSQL (migration 0018). Ils refusent aussi de vider la table.
- **Un essai de l'assistant rend ses numéros.** PostgreSQL garde les trous laissés par une annulation. Sans correction, chaque proposition sautait des numéros de commande et de carte, et le lot validé ne ressemblait plus à l'essai montré : il était refusé à chaque fois.
- **Reprise d'une base SQLite** par `python -m atelier.sqlite_import`, vers une base vide, en une transaction, avec relecture de chaque ligne. L'ancien fichier n'est jamais modifié.
- **SQLite reste** pour les tests rapides, les outils en mémoire, l'essai sans Docker et le plan B de la démo, qui marche donc même si PostgreSQL ne démarre pas. La CI passe tous les tests sur les deux.

## Alternatives rejetées
- **Attendre la démo :** décision remplacée par la porteuse du projet.
- **Abandonner SQLite :** il faudrait un serveur pour chaque test et pour l'essai sans Docker, et le plan B dépendrait de ce qu'il doit remplacer.
- **Reprise automatique au démarrage :** elle passerait avant les données de départ (ADR 0049).
- **PostgreSQL 18 :** son image range les données ailleurs dans le volume ; aucun besoin ici.

## Conséquences
- Un service de plus : le premier démarrage télécharge une image.
- Le mot de passe de la base se choisit avant le premier démarrage ; ensuite il est dans le volume.
- Changer de version majeure de PostgreSQL demandera une sauvegarde et une restauration.
- Pas de sauvegarde automatique : une commande est donnée dans `docs/installation.md`.
- Les heures restent en UTC, sans fuseau (ADR 0020).
