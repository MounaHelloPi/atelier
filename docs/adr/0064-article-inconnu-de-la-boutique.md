# ADR 0064 : Un article n'a pas besoin d'exister dans la boutique

- **Statut :** Accepté
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0018 (« un SKU inconnu est refusé » à la saisie d'un ordre)

## Contexte
Pour lancer un nouvel article, la propriétaire devait recopier une référence de la boutique, et toute couleur ou taille que la boutique n'avait pas était refusée. Or l'atelier fabrique souvent avant que l'article soit en vente. La porteuse du projet l'a demandé le 25 décembre 2026 : « un nouvel article pas forcément connu par la boutique ».

## Décision
- Une commande accepte toute référence bâtie sur l'article : le début de ses pièces déjà faites, ou son nom s'il est nouveau (« Pantalon large » donne `PANTALON-LARGE-ROUGE-52`). La boutique n'est pas interrogée.
- Un article déjà en vente garde la référence de la boutique : elle s'écrit une fois, et la boutique la vérifie.
- Toute autre référence doit être connue de la boutique, sinon elle est refusée comme mal écrite. La règle est la même par formulaire et par l'assistant, qui n'invente donc toujours aucune référence.
- À l'envoi, les pièces que la boutique ne connaît pas encore restent en attente ; les autres partent. L'écran donne la référence à créer dans la boutique, puis « Renvoyer » suffit.
- Ou la propriétaire choisit « Garder à l'atelier » (sa décision du 25 décembre 2026) : ces pièces ne partiront plus, et la commande peut se terminer sans elles. Le choix est tracé au journal ; il ne s'annule pas à l'écran, comme pour le surplus de coupe.
- Le contrat avec la boutique et les consignes de l'assistant ne changent pas.

## Alternatives rejetées
- **Accepter n'importe quelle référence :** une faute de frappe ne se verrait qu'à l'envoi.
- **Créer l'article dans la boutique depuis l'atelier :** le contrat ne le permet pas (ADR 0018), et la boutique est suspendue.

## Conséquences
- Une boutique injoignable n'empêche plus de commander un article de l'atelier.
- Le bouton n'apparaît qu'après un essai d'envoi : seule la réponse de la boutique dit qu'elle ne connaît pas une pièce.
- Si la boutique donne une autre référence au même article, elle ne se corrige pas à l'écran.
