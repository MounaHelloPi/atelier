# ADR 0031 : Une démarche guidée « Préparer ma journée », en plus du chat

- **Statut :** Remplacé par 0066
- **Date :** 2026-12-12
- **Complète :** ADR 0025 (chat et mode secours), ADR 0027 (pages du serveur et htmx)
- **Modifié par :** ADR 0045 (plus d'écran Soucis)

## Contexte
L'accueil montre l'atelier, mais ne dit pas par où commencer : neuf entrées de menu, et il faut savoir qu'un article vient avant un ordre. La porteuse du projet a validé le 12 décembre 2026 une démarche en quatre écrans. L'ADR 0025 réserve les formulaires aux pannes de l'agent ; ces écrans servent aussi quand l'agent fonctionne.

## Décision
- Quatre écrans, une question chacun : mon équipe, mes commandes, un souci ?, mon plan. L'accueil indique la prochaine étape. Le chat reste à côté.
- Ces écrans servent en temps normal. Le reste de l'ADR 0025 ne change pas : les autres formulaires restent le mode secours.
- **Mêmes fonctions, mêmes contrôles** que les écrans du menu. Le plan passe par les mêmes routes ; `?journee=1` choisit seulement l'écran affiché ensuite.
- **L'avancement se lit dans les données**, il n'est pas enregistré. Équipe : quelqu'un est arrivé. Commandes : un ordre est lancé et pas terminé. Souci : un imprévu ou un blocage du jour, ou la réponse « tout va bien », notée au journal. Plan : le plan suivi tient encore (aucune absente affectée, aucune carte faisable oubliée) et aucun autre n'attend.
- **La présence vient du pointage**, jamais de la propriétaire.
- Une opération nouvelle se crée par son nom ; le code est calculé.
- « Créer et lancer la commande » fait les deux d'un seul geste, ou rien.

## Alternatives rejetées
- **Enregistrer l'étape en cours :** elle serait fausse dès que la propriétaire passe par un autre écran ou par le chat.
- **Plan « fait » s'il a été validé aujourd'hui :** il resterait « fait » après le départ d'une ouvrière ou l'arrivée d'un nouvel ordre.
- **Copier les routes du plan :** deux vérifications à garder identiques.
- **Laisser la propriétaire cocher les présentes :** contraire au pointage (ADR 0015).

## Conséquences
- Aucune table ni migration : les données fictives de la démo restent valables.
- Un plan peut redevenir « à faire » dans la journée ; c'est voulu.
- À essayer par une personne qui ne connaît pas l'outil.
