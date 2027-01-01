# ADR 0070 : Un lot commencé compte pour ce qui reste, et se signale le lendemain

- **Statut :** Accepté
- **Date :** 2027-01-01
- **Remplace en partie :** ADR 0061 (« un lot commencé compte pour son temps entier »)
- **Complète :** ADR 0019 et 0021 (lot en pause, départ oublié)

## Contexte
Le plan reprend les lots commencés la veille, mais comptait leur temps entier : la charge affichée était trop haute. Et si une ouvrière oubliait de pointer son départ, son lot restait « en cours » sans que rien ne le dise à la propriétaire. La porteuse du projet a demandé le 1er janvier 2027 de corriger les deux avant la démo.

## Décision
- **Temps qui reste :** temps estimé du lot, moins le temps déjà passé d'après les pointages. L'écran dit « Reste environ 1 h 20 ». Les totaux, le choix des ouvrières et l'alerte de retard suivent ce calcul.
- **Jamais moins d'un dixième** du temps estimé tant que le lot n'est pas fini : un lot plus long que prévu n'affiche ni zéro, ni dépassement.
- **Départ oublié :** le temps d'un lot ouvert depuis un autre jour n'est pas connu, donc pas compté. L'accueil et « À faire » demandent de noter ce départ ; le formulaire s'ouvre rempli, sauf l'heure.
- **Lots en pause depuis un autre jour :** une ligne à l'accueil donne leur nombre, sans prénom. Un lot bloqué n'y est pas, il est déjà signalé.
- **Assistant :** ses outils et ses consignes ne changent pas, et il ne reçoit pas le temps déjà passé.

## Alternatives rejetées
- **Demander combien de pièces sont faites au départ :** plus juste, mais une saisie de plus chaque soir pour chaque ouvrière.
- **Noter le départ tout seul, à une heure fixe :** l'heure serait inventée, et les durées fausses.
- **Lister les lots en retard par ouvrière :** ce serait les comparer (ADR 0024).

## Conséquences
- Le reste est une estimation : il suppose que le travail avance au rythme prévu.
- Si l'ouvrière finit le lot avant que son départ oublié soit noté, la nuit compte encore dans la durée de ce lot (corrigé par l'ADR 0071).
