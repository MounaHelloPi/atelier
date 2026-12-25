# ADR 0055 : Le motif d'un refus se dit aussi à l'assistant

- **Statut :** Accepté
- **Date :** 2026-12-24
- **Complète :** ADR 0050 (refuser un plan avec son motif), ADR 0038 (l'agent sert au texte libre)

## Contexte
« Refuser ce plan » propose trois motifs à l'écran. L'ADR 0050 laissait le texte libre pour plus tard, car un nouvel outil de l'agent exige une eval réelle. La tâche 8.14 en demande une : les deux sont faits ensemble.

## Décision
- **Un outil de plus, `refuse_plan`.** L'agent traduit la phrase (« pas trop pour B2 ») dans les trois demandes de l'écran : commande d'abord, ouvrière à soulager, lot qui change trop de mains. Il n'en a pas d'autre.
- **Le même code que l'écran** refuse le plan et en refait un, après la réponse de l'agent, sans second appel au modèle. Le nouveau plan arrive dans une carte à valider. La conversation dit la demande suivie, ou pourquoi le plan ne change pas.
- **Pas de carte pour confirmer le refus :** elle vient de le dire, et rien ne change dans l'atelier. Un clic sur l'écran ne demande pas de confirmation non plus.
- **Sans motif clair, rien n'est refusé :** l'agent demande ce qui ne va pas.
- **La demande vaut pour ce plan seulement.** `regles.txt` ne change pas (ADR 0053).
- Refus impossible par l'assistant dans deux cas, dits à la propriétaire :
  - elle a déplacé des travaux dans le plan : l'écran prévient qu'ils seraient perdus ;
  - le plan fait partie d'un lot de changements : il n'existe pas encore à part.

## Alternatives rejetées
- **Ajouter les demandes à `request_plan` :** une demande de plan et un refus ne se tracent pas pareil, et l'agent refuserait sans le vouloir.
- **Garder le motif en texte dans le journal :** le code ne saurait pas le suivre.
- **Une demande dans un lot de changements :** possible plus tard, si le besoin se montre à l'usage.

## Conséquences
- L'agent peut mal traduire : la demande suivie est affichée avec le nouveau plan, et rien n'est validé sans la propriétaire.
- Quatre cas d'eval de plus. Fusion seulement après une eval réelle acceptée.
