# ADR 0067 : Une commande lancée se corrige, se suspend ou s'annule

- **Statut :** Accepté
- **Date :** 2026-12-26
- **Remplace en partie :** ADR 0016 (copie figée au lancement), ADR 0039 (annulation réservée au lot de changements défait)
- **Complète :** ADR 0026 (blocages), ADR 0056 (arrêt d'un lot en cours)

## Contexte
Après le lancement, seules l'urgence et la mise en attente de certains lots étaient possibles. Une erreur de saisie ou un client qui renonce restait sans solution. La porteuse du projet l'a demandé le 26 décembre 2026 : « une commande doit pouvoir être corrigée, annulée ou suspendue ». Le point délicat est le travail déjà commencé.

## Décision
- **Suspendre** : une date sur la commande (`suspended_at`), pas un état de plus. Toutes ses cartes sont bloquées avec la cause « suspendue », lue par le code. Le travail en cours se termine ; rien d'autre ne commence, au pointage non plus. Le plan suivi garde les cartes, et la reprise les rend telles quelles.
- **Corriger** : quantité, retrait ou ajout d'une couleur et d'une taille tant que sa coupe n'a pas commencé ; ajout impossible quand tout est coupé. L'échéance et la consigne se corrigent jusqu'à la fin, les temps prévus non. Hors de cette correction, le garde-fou qui fige un ordre lancé reste en place.
- **Annuler** (choix de la porteuse du projet, 26 décembre 2026 : tout arrêter tout de suite) : à tout moment avant la fin, sauf avec un envoi en attente. Les lots en cours s'arrêtent, comme après une panne ; les pièces finies pas encore envoyées sont notées gardées à l'atelier ; celles déjà envoyées ne changent pas.
- Dans les trois cas, rien n'est effacé, tout est au journal, et rien n'est redonné tout seul : la propriétaire refait le plan si elle veut.
- L'agent ne reçoit aucun nouvel outil ; ses consignes et ses schémas ne changent pas.

## Alternatives rejetées
- **Finir les lots commencés avant d'annuler :** l'atelier continuerait à travailler pour une commande annulée.
- **Annuler seulement avant la coupe :** laisse sans réponse le cas où un client renonce en cours de route.
- **Un état « suspendu » :** il faudrait retenir l'état d'avant pour y revenir.
- **Un blocage par lot pour suspendre :** l'opération suivante de chaque lot resterait libre.

## Conséquences
- Une colonne et une migration (0022).
- Le tissu coupé d'une commande annulée n'est pas suivi : pas de gestion de matière à l'atelier.
- Un plan à valider qui compte une commande suspendue depuis est refusé, avec son motif ; il se refait.
