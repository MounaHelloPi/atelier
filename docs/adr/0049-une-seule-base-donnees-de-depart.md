# ADR 0049 : Une seule base, remplie avec des données de départ

- **Statut :** Accepté ; partiellement remplacé par 0052
- **Date :** 2026-12-24
- **Remplace :** ADR 0044 et ADR 0046
- **Modifie :** ADR 0030 (la date simulée ne sert plus qu'au plan B)
- **Remplacé en partie par :** ADR 0052 (plus de plan B)

## Contexte
Le mode démo ouvrait un second atelier, avec sa base et sa date (ADR 0044). La porteuse du projet a décidé le 24 décembre 2026 de remplir la base du mode réel ; le mode démo ne change plus que l'affichage du compteur de contexte, de tokens et d'appels d'outils de l'assistant.

## Décision
- Une seule base, un seul atelier, à l'heure réelle.
- Au démarrage dans Docker, une base vide reçoit des données de départ fictives (`python -m atelier.demo --si-vide`) : ouvrières et compétences, machines, articles, commandes, et une semaine de travail terminée la veille au soir. Des lots sont ouverts depuis hier et personne n'est encore arrivé. Une base qui contient déjà quelque chose n'est jamais touchée.
- Le mode démo est le réglage existant du compteur (`assistant_meter`, écran « Paramètres »). Il ne change aucune donnée.
- `compose.demo.yaml`, `python -m atelier.demo_mode` et le changement d'atelier à l'écran sont supprimés.
- Le plan B reste (`compose.secours.yaml`) : date fixée, connexion coupée, base SQLite à part. La règle de l'ADR 0034 ne change pas : la connexion ne se coupe jamais sur l'atelier réel.

## Alternatives rejetées
- **Garder deux bases :** décision de la porteuse du projet.
- **Remplir par une commande à part :** une étape de plus ; l'atelier s'ouvrirait vide.
- **Supprimer le plan B :** il protège la démo, et ne touche pas la base unique.

## Conséquences
- « Remettre la démo à zéro » disparaît. Pour recommencer : sauvegarder puis restaurer, ou effacer la base (`docs/installation.md` §4).
- Les données de départ vieillissent : remplies en décembre, elles montrent en janvier des échéances dépassées. Refaire la base la veille ou le matin de la démo.
- Le premier démarrage prend environ une minute de plus.
- Avant un usage réel, retirer `python -m atelier.demo --si-vide` de `compose.yaml`, sinon une base neuve reçoit des données inventées.
