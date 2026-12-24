# ADR 0044 : Le mode démo se choisit à l'écran, avec deux bases séparées

- **Statut :** Remplacé par l'ADR 0049 ; avant : Accepté
- **Date :** 2026-12-23
- **Complète :** ADR 0030 (semaine fictive et date simulée), ADR 0034 (connexion de la propriétaire)

## Contexte
Le mode démo se choisissait au démarrage, par une variable et une commande. La porteuse du projet veut l'activer et le couper depuis les paramètres, et a choisi le 23 décembre 2026 deux bases séparées : changer de mode n'efface rien.

## Décision
- Écran « Paramètres » : passer en mode démo, revenir à l'atelier, remettre la démo à zéro. Chaque action demande une confirmation.
- La base de démo est un second fichier SQLite, à côté du premier : `atelier.db` et `atelier-demo.db`. Aucun réglage à ajouter.
- **Deux applications complètes dans le même serveur**, chacune avec sa base, son heure et sa boutique. La première étape de chaque requête choisit l'une ou l'autre. Une donnée ne peut donc pas passer d'un atelier à l'autre par oubli d'un filtre.
- L'heure simulée ne vaut que pour les requêtes de la démo : un pointage réel n'a jamais une heure de démo.
- **La connexion est commune** : mot de passe, session et journal des accès restent dans la base réelle, à l'heure réelle. Les deux modes demandent le mot de passe. `ATELIER_AUTH=desactivee` reste réservé au mode fixé au démarrage.
- La démo n'envoie rien à la vraie boutique : la sienne est en mémoire.
- La semaine est préparée dans un autre processus, puis prend la place de l'ancienne quand elle est prête. En cas d'échec, rien ne change.
- Le mode est gardé dans la base réelle (table `setting`) et survit à un redémarrage. Chaque changement est au journal.
- `ATELIER_DEMO_NOW` et `compose.demo.yaml` restent, comme secours : le mode est alors fixe et l'écran le dit.

## Alternatives rejetées
- **Une seule base avec une marque « démo » sur chaque ligne :** un filtre oublié mélangerait les données.
- **Redémarrer le serveur à chaque changement :** l'écran de la propriétaire ne peut pas le faire sans droits de plus.
- **Un mot de passe propre à la démo :** un de plus à retenir, et la démo répondrait « aucun mot de passe » après chaque remise à zéro.

## Conséquences
- Le mode vaut pour tout le serveur : pendant la démo, le pointage et le grand écran montrent aussi l'atelier inventé. L'écran le dit avant de changer.
- La première ouverture et la remise à zéro prennent une vingtaine de secondes.
- La date de la démo est fixe (vendredi 15 janvier 2027, 9 h).
- Une table de plus (migration 0017). Avec une autre base que SQLite, le mode ne se choisit pas à l'écran.
