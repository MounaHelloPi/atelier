# ADR 0071 : La nuit d'un départ oublié n'entre pas dans le temps mesuré

- **Statut :** Accepté
- **Date :** 2027-01-01
- **Complète :** ADR 0019 (durée d'un lot) et ADR 0070 (départ oublié signalé)

## Contexte
Si l'ouvrière oublie de pointer son départ et finit son lot le lendemain avant toute correction, la nuit comptait dans la durée du lot. La médiane, qui sert à estimer les prochains lots, pouvait en être faussée. La porteuse du projet a demandé la correction le 1er janvier 2027.

## Décision
- Un travail commencé un jour et fini un autre, sans départ entre les deux, a une durée inconnue : il compte pour zéro dans le temps passé.
- Un lot fini dont une partie du temps est inconnue n'entre pas dans la médiane, ni dans le nombre de lots mesurés.
- Le calcul se refait à chaque lecture : les lots déjà finis sont corrigés aussi, sans toucher aux pointages.
- Un départ noté avant la fin du lot rend son temps de nouveau complet, comme avant.

## Alternatives rejetées
- **Refuser la fin du lot tant que le départ manque :** l'ouvrière serait bloquée au pointage.
- **Inventer une heure de départ :** la durée serait fausse, sans que rien ne le dise.

## Conséquences
- Il faut un lot de plus pour atteindre les 5 lots de la médiane.
- Un travail qui dépasse vraiment minuit ne serait pas mesuré : l'atelier travaille de jour.
