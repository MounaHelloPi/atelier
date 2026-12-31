# ADR 0062 : Les prénoms remplacent les codes, à l'écran et chez l'assistant

- **Statut :** Accepté ; partiellement remplacé par 0063
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0022 (prénoms refusés avant l'envoi au modèle)

## Contexte
L'agent ne recevait que des codes d'ouvrières (`C01`), et un message qui contenait un prénom était refusé avant l'envoi. La propriétaire devait donc connaître les codes pour parler à l'assistant, et lisait « Prénom (C01) » partout. La porteuse du projet a demandé le 25 décembre 2026 de remplacer les codes par des prénoms et de supprimer ce contrôle.

## Décision
- Les écrans, les cartes et l'assistant désignent une ouvrière par son prénom. L'assistant le lit dans ses outils et l'écrit dans ses propositions ; le code de l'application le traduit en code d'ouvrière avant tout contrôle (`names.py`).
- Plus aucun texte n'est refusé ou masqué à cause d'un prénom : message, motif de correction, nom de machine, d'article ou d'opération, consigne.
- Un prénom inconnu, ou porté par deux ouvrières, n'est jamais deviné : la proposition est refusée et l'assistant demande qui c'est.
- Deux ouvrières ne peuvent plus être créées avec le même prénom (casse et accents ignorés) : l'écran demande d'ajouter une initiale, « Amina B. ». Si la base en contient déjà, le code s'ajoute entre parenthèses.
- Le code reste l'identifiant en base et dans le journal des pointages, et ce que l'ouvrière tape pour pointer (ADR 0015). Il ne s'affiche plus que dans « Ouvrières », comme « Code pour pointer ».

## Alternatives rejetées
- **Envoyer le code et le prénom au modèle :** il reprendrait parfois le code dans ses réponses.
- **Pointer par prénom :** ce serait un autre parcours pour les ouvrières, non demandé.
- **Garder un avertissement avant l'envoi :** la porteuse du projet a demandé de supprimer le contrôle.

## Conséquences
- Les prénoms partent chez Anthropic : ceux que la propriétaire écrit, et ceux de l'équipe dès que l'assistant lit les ouvrières, les cartes, les machines ou le plan. Ils sont aussi dans la conversation et sa trace, gardées en base.
- Les données sont fictives aujourd'hui. Avant tout usage réel, ce point s'ajoute à la décision sur les données personnelles (autorisation INPDP et avis juridique, `docs/planification.md`).
- Rien d'autre ne change : ni motif personnel, ni comparaison, ni classement d'ouvrières.
- La consigne, les outils et les cas d'eval changent : une eval réelle est à refaire.
