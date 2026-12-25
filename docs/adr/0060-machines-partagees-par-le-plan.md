# ADR 0060 : Le plan partage les machines, en partant des habitudes

- **Statut :** Proposé
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0056 (placement figé, travail réservé à celles qui sont placées, machine réparée sans ouvrière)
- **Complète :** ADR 0038 et 0047 (planificateur), ADR 0042 (gestes sur le plan)

## Contexte
Avec l'ADR 0056, l'ouvrière choisie à l'écran « Machines » y restait et ne recevait que ce travail. La porteuse du projet a demandé le 25 décembre 2026 que l'affectation se fasse en préparant le plan : le choix de l'écran « Machines » est la valeur par défaut de chaque jour, et change s'il y a un besoin. Son exemple : `C01` (assemblage et finition) a l'habitude de la piqueuse 1 ; si elle reçoit une finition et qu'une assembleuse avec un lot d'assemblage n'a pas de machine, celle-ci prend la piqueuse 1.

## Décision
- **Habitude :** `machine.worker_id` ne dit plus où l'ouvrière est, mais qui a la machine par défaut. Elle ne limite pas son travail.
- **Machine du jour :** elle est dans le plan (`plan_machine`). Une machine va à **une seule ouvrière dans tout le plan** ; une ouvrière peut en avoir une par travail. Un travail sans machine notée n'a pas de limite.
- **Le code choisit, pas l'agent.** À début égal, une carte va à celle dont c'est la machine habituelle ; une autre prend d'abord une machine sans habituée. Si une ouvrière reste sans travail alors que les machines sont prises, le code essaie de lui donner celle d'une autre, et garde l'essai seulement s'il est meilleur : moins de cartes sans ouvrière, puis moins de retards, puis lots finis plus tôt au total.
- **Le vérificateur refuse** une carte dont l'ouvrière n'a pas de machine dans le plan. Un travail commencé lui reste toujours, et sa machine ne lui est pas reprise.
- **La propriétaire change la machine du jour** sur le plan à valider. Deux ouvrières du même travail échangent leurs machines ; sinon celle qui prend la machine prend aussi le travail prévu dessus. L'habitude ne change pas. Préparer un nouveau plan repart des habitudes.
- **Panne :** elle touche celle qui a la machine dans le plan suivi, et seulement ses cartes de ce travail. L'habitude reste notée pour le jour où la machine remarche. Rien n'est redonné tout seul.
- **Assistant :** « placer une ouvrière » change l'habitude, puis le plan est refait. Il lit aussi la machine du jour.

## Alternatives rejetées
- **Partager une machine à tour de rôle dans la journée :** les durées sont des estimations ; au premier retard, deux ouvrières seraient sur la même machine.
- **Garder l'habitude en priorité absolue :** l'exemple de la porteuse du projet serait impossible.
- **Une affectation par jour, à part du plan :** deux vérités à garder d'accord.

## Conséquences
- Migration 0020 : table `plan_machine`. Aucune donnée à reprendre : un plan d'avant reçoit ses machines à la validation suivante.
- Une ouvrière qui fait deux travaux garde deux machines toute la journée. C'est le prix d'une règle simple.
- La semaine passée des données de départ ne change pas ; les machines y sont notées la veille au soir.
- La consigne de l'assistant et la réponse de `list_machines` changent : l'eval réelle déjà prévue pour les tâches 8.14 et 8.21 couvre aussi ce changement.
