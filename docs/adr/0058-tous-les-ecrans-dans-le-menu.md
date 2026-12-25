# ADR 0058 : Tous les écrans dans le menu, sans page « Plus »

- **Statut :** Accepté
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0042 (menu à cinq entrées, page « Plus »)

## Contexte
Le menu avait cinq entrées et « Plus » menait à une page de tuiles : un clic de trop, et un mot qui ne dit pas ce qu'il cache. La porteuse du projet a demandé le 25 décembre 2026 de supprimer la page `/plus` et son entrée, de mettre tous les écrans dans le menu, et d'y donner une entrée à « Planifier » et une à « Plan du jour ».

## Décision
- Le menu montre tous les écrans, dans cet ordre :
  - Accueil, À faire, Commandes (ajoutée le même jour, à la demande de la porteuse du projet), Planifier, Plan du jour, Envois, Assistant ;
  - « Mon atelier » : Ouvrières, Machines, Articles, Opérations ;
  - « Écrans pour l'atelier » : Grand écran, Pointage ;
  - Paramètres, Se déconnecter.
- Trois nombres restent visibles : décisions en attente, commandes à envoyer, machines en panne.
- Sur téléphone, un bouton « Menu », en haut, ouvre cette même liste (`popover`, sans script). La barre du bas disparaît.
- La page `/plus` n'existe plus.

## Alternatives écartées
- **Garder une barre en bas du téléphone avec les écrans courants :** quatorze entrées n'y tiennent pas, et un bouton pour le reste serait un « Plus » sous un autre nom.
- **Rediriger `/plus` vers l'accueil :** personne n'a encore cette adresse en favori.

## Conséquences
- Plus d'entrées à lire d'un coup : l'ordre et les titres de groupe servent à s'y retrouver.
- Sur téléphone, changer d'écran demande deux touches au lieu d'une.
- « Présentes : 4 sur 6 », dit par l'ancienne tuile, se lit sur l'accueil et dans « Ouvrières ».
