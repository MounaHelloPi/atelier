# ADR 0048 : Refuser un plan dit ce qui ne va pas, et le code en tient compte

- **Statut :** Proposé
- **Date :** 2026-12-24
- **Complète :** ADR 0038 (plan construit par le code) et ADR 0041 (critères du planificateur)

## Contexte
Le planificateur est déterministe : même atelier, mêmes règles, même plan. « Refuser ce plan » notait seulement le refus. Si rien n'avait bougé, « Proposer un plan » redonnait le plan refusé, sans le dire. La porteuse du projet a demandé que le refus serve à quelque chose (24 décembre 2026).

## Décision
- **Refuser pose une question : « Qu'est-ce qui ne va pas ? »** Trois réponses donnent aussitôt un autre plan, à valider :
  1. une commande doit passer d'abord : avant les urgentes, après les travaux commencés ;
  2. une ouvrière a trop de travail : ses cartes pas commencées vont aux autres, sauf si elle seule sait les faire ;
  3. un lot change trop de mains : critère `same_worker` de l'ADR 0041, avec sa limite (jamais si la carte finit après l'échéance).
- Deux autres sorties : revenir au plan pour donner un travail soi-même, ou refuser sans refaire de plan.
- **La demande vaut pour ce plan seulement.** `regles.txt` ne change pas, `same_worker` reste non activé. Un deuxième refus s'ajoute au premier ; « Replanifier » repart des règles.
- **L'écran le dit.** Un plan qui suit une demande la rappelle. Un plan identique à un plan refusé depuis la dernière validation est annoncé comme tel, avec la raison.
- La demande est tracée avec le refus (`plan.rejected`) et avec le nouveau plan (`plan.decision`). Le vérificateur ne change pas.

## Alternatives rejetées
- **Tirer un autre plan au hasard :** différent, pas meilleur, et impossible à expliquer.
- **Texte libre traduit par l'agent, tout de suite :** changer les outils de l'agent exige une eval réelle avant la fusion, et le refus doit marcher sans agent (ADR 0038). À joindre à la tâche 8.14, qui demande déjà cette eval.
- **Garder la demande pour les plans suivants :** ce serait une règle de plus, invisible.

## Conséquences
- Refuser une carte de plan dans l'assistant mène au même écran.
- Les travaux déplacés à la main ne passent pas dans le nouveau plan : l'écran prévient avant.
- « Trop de travail » est une demande de la propriétaire, pas une mesure : aucune charge n'est affichée (ADR 0024).
