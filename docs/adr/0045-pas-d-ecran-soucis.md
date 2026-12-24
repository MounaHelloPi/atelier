# ADR 0045 : Pas d'écran Soucis, un souci se note là où il se trouve ou se dit à l'assistant

- **Statut :** Accepté
- **Date :** 2026-12-24
- **Modifie :** ADR 0022 (imprévus en texte libre), ADR 0026 (où se déclare un blocage), ADR 0031 (étapes de la journée)

## Contexte
L'écran Soucis rassemblait les pannes, les commandes en attente, les absences et les imprévus en texte libre. Les pannes et les absences ont déjà leur écran, et l'assistant comprend le texte libre (ADR 0039). La porteuse du projet a décidé le 24 décembre 2026 de supprimer cet écran : « s'il y a un souci, on utilise les formulaires ou bien l'assistant ».

## Décision
- Les écrans Soucis et Imprévus sont supprimés, avec leur étape dans « Préparer ma journée » : il reste équipe, commandes, plan.
- Chaque souci a un seul formulaire, là où on le voit : une panne dans « Machines », une absence dans « Ouvrières », une matière ou une consigne qui manque dans « À faire », sur la commande.
- Un travail entier arrêté (le fil du surjet, par exemple) se dit à l'assistant ; il se lève aussi dans « Machines », sans agent.
- Un texte libre va à l'assistant. Le code construit donc tous les plans demandés à l'écran.

## Conséquences
- Plus de liste unique de ce qui est arrêté : « À faire » montre les commandes en attente, « Machines » les pannes, le plan les lots sans ouvrière présente qui sache les faire.
- Le code de lecture des imprévus (`planning/incidents.py`), sa table et ses cas d'eval restent, sans écran. Les retirer change l'empreinte de l'eval : à faire avec la prochaine eval réelle.
- La consigne de l'assistant cite encore l'écran Soucis. La corriger demande une eval réelle avant la fusion : PR à part.

## Alternatives écartées
- **Garder l'écran sans son entrée de menu :** deux endroits pour dire la même chose, et un écran que personne ne trouve.
- **Tout confier à l'assistant :** une matière manquante ne pourrait plus se noter sans agent, contre l'ADR 0038.
