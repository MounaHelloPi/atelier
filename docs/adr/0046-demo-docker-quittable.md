# ADR 0046 : La démo lancée par Docker se quitte à l'écran

- **Statut :** Remplacé par l'ADR 0049
- **Date :** 2026-12-24
- **Modifie :** ADR 0044 (dernier point de la décision), ADR 0030 (rôle de `compose.demo.yaml`)

## Contexte
La commande Docker de la démo fixait le mode et ouvrait une autre base que l'atelier réel. La porteuse du projet, après essai, ne pouvait pas revenir à son atelier.

## Décision
- `compose.demo.yaml` ouvre l'atelier habituel, déjà passé en mode démo (`python -m atelier.demo_mode`, avant le serveur). Le retour se fait à l'écran.
- « Revenir à mon atelier » est aussi dans le bandeau du mode démo, et ne demande plus de confirmation : rien n'est effacé.
- Le mode fixe reste, dans `compose.secours.yaml` : c'est le plan B, connexion désactivée, sur une base à part.

## Alternatives rejetées
- **Garder le mode fixe et mieux l'expliquer :** il faudrait encore une commande pour revenir.
- **Supprimer le mode fixe :** la connexion ne peut être coupée que sur une base sans données réelles.

## Conséquences
- Un redémarrage du poste rouvre la démo si elle a été lancée par cette commande.
- L'ancienne semaine de démo (volume `atelier-demo`) ne sert plus qu'au plan B ; le mot de passe est celui de l'atelier réel.
