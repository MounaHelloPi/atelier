# ADR 0066 : Plus de démarche guidée, une seule adresse par écran

- **Statut :** Proposé
- **Date :** 2026-12-25
- **Remplace :** ADR 0031 (démarche guidée « Préparer ma journée »)

## Contexte
« Préparer ma journée » montrait l'équipe, les commandes et le plan sous des adresses `/journee/…`, en double des écrans du menu. Depuis, l'accueil pose la question du moment avec un seul bouton (ADR 0042) et tous les écrans sont dans le menu (ADR 0058). La porteuse du projet a accepté le 25 décembre 2026 de retirer la démarche.

## Décision
- Un écran a une seule adresse : « Ouvrières », « Commandes », « Plan du jour ». Plus d'étapes en haut des écrans, ni de `?journee=1`.
- L'accueil guide seul : il mène à l'écran de la prochaine chose à faire, avec les mêmes conditions qu'avant.
- Ce que seule la démarche montrait est gardé : « Personne dans l'équipe ne connaît encore… » passe dans « Commandes ».
- L'écran séparé des compétences disparaît : « Ouvrières » le fait déjà. Le lien d'une carte de l'assistant y ouvre la bonne ouvrière.
- Les anciennes pages `/journee/…` redirigent ; `/journee` seul, sans lien depuis longtemps, n'existe plus.

## Alternatives rejetées
- **Garder la démarche sans lien :** des écrans que personne ne trouve, à tenir à jour quand même.
- **Retirer aussi les redirections :** un favori ou un onglet resté ouvert donnerait une page d'erreur.

## Conséquences
- Plus de bouton « Continuer » d'un écran à l'autre : la suite se lit à l'accueil.
- L'essai par une personne qui ne connaît pas l'outil part de l'accueil.
