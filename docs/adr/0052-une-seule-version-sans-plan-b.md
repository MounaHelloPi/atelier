# ADR 0052 : Une seule version de l'atelier, sans plan B

- **Statut :** Accepté ; partiellement remplacé par 0054
- **Date :** 2026-12-24
- **Remplace en partie :** ADR 0034 point 7 (`ATELIER_AUTH=desactivee`), ADR 0030 (`ATELIER_DEMO_NOW`, date simulée), ADR 0048 et 0049 (plan B sur une base SQLite à part)
- **Remplacé en partie par :** ADR 0054 (plus de SQLite)

## Contexte
Un plan B protégeait la démo : le même atelier, sans connexion, à une date fixée, sur une base SQLite à part (`compose.secours.yaml`). La porteuse du projet a demandé le 24 décembre 2026 de le supprimer : la version finale est celle qui sera démontrée.

## Décision
- **Une seule version** : `compose.yaml`, PostgreSQL, connexion obligatoire, mot de passe créé à la première connexion (ADR 0051), heure réelle.
- Sont supprimés : `compose.secours.yaml`, l'option `-Secours` de `demarrer.ps1`, `ATELIER_AUTH`, `ATELIER_DEMO_NOW` et leurs bandeaux.
- **Aucun réglage ne coupe la connexion.** Une ancienne ligne `ATELIER_AUTH=desactivee` restée dans `.env` est sans effet : l'atelier démarre et demande le mot de passe.
- **SQLite reste** pour les tests rapides, les outils en mémoire, l'essai sans Docker (avec connexion) et la reprise d'une ancienne base (ADR 0048). Ce n'est pas une version à démontrer.
- L'horloge simulée reste dans le code pour jouer les données de départ (ADR 0049) et pour les tests ; aucun réglage ne l'ouvre.

## Alternatives rejetées
- **Garder le plan B sans en parler :** une seconde version à tester et à expliquer, et un réglage qui coupe la connexion.
- **Retirer aussi SQLite :** chaque test demanderait un serveur PostgreSQL ; la CI passe déjà tous les tests sur les deux.

## Conséquences
- Si PostgreSQL ou Docker ne démarre pas le jour de la démo, il ne reste que la vidéo de secours : la répétition et la vidéo deviennent indispensables.
- Mot de passe oublié : la commande `definir-mot-de-passe`, l'atelier démarré.
- Le volume Docker `atelier-demo` d'un ancien essai du plan B ne sert plus. Il n'est pas effacé tout seul.
