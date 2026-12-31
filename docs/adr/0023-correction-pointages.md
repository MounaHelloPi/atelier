# ADR 0023 : Correction des pointages par ajout ou annulation, jamais par modification

- **Statut :** Accepté ; partiellement remplacé par 0039
- **Date :** 2026-12-10
- **Complète :** ADR 0016

## Contexte
La propriétaire doit pouvoir corriger les pointages, avec un motif tracé (SPEC §4 « Suivi », tâche 2.4). Cas fréquent : un départ oublié laisse un lot « en cours » toute la nuit ; l'ouvrière ne peut plus commencer d'autre lot, et la durée du lot (donc la médiane) est fausse. L'ADR 0016 impose un journal en ajout seul ; les heures de pointage servent aux durées et à la médiane, et ne doivent pas pouvoir être réécrites sans trace (l'évaluation est retirée de la démo, ADR 0024).

## Décision
- Un pointage n'est **jamais modifié ni supprimé**. Corriger, c'est ajouter une ligne :
  - **ajout** d'un pointage oublié (arrivée, départ, début ou fin de lot) à une heure passée, saisie dans le fuseau de l'atelier ; ses effets sur la carte sont appliqués (départ oublié : le lot en cours passe en pause ; fin oubliée : le lot est terminé) ;
  - **annulation** d'un pointage erroné : une ligne `punch_correction` le marque annulé ; il reste en base et dans l'historique, mais n'est plus compté nulle part (présence, durées, médiane, titulaire d'un lot, plan).
- Un pointage qui a changé l'état d'une carte ne s'annule que s'il s'agit d'un départ ou d'une sortie, dernier pointage de la carte : le lot redevient « en cours ». Les autres (début, fin de lot) se corrigent en ajoutant le pointage manquant.
- Motif obligatoire, 500 caractères au plus, sans prénom d'ouvrière (même contrôle que l'ADR 0022) ; chaque correction est un événement `punch.corrected` du journal.
- Seule la propriétaire corrige, depuis l'écran des ouvrières. L'agent n'a aucun outil de correction (interdit par `CLAUDE.md`).

## Alternatives rejetées
- Modifier l'heure d'un pointage : la valeur d'origine disparaît, la correction n'est plus lisible.
- Supprimer un pointage : contraire au journal en ajout seul.
- Annuler aussi les débuts et fins de lot : il faudrait remettre en arrière des cartes « terminées », état final (ADR 0016), parfois déjà envoyées à la boutique.

## Conséquences
Toutes les lectures de pointages passent par les pointages valides (`valid_punches`). Une heure ajoutée dans le passé ne devient pas le « dernier pointage » d'une ouvrière : les règles du pointage en direct restent inchangées. Rôle « responsable d'atelier » non créé : seule la propriétaire corrige (idée gardée dans `docs/planification.md`).
