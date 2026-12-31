# ADR 0056 : Une ouvrière placée sur une machine, « Sans tâche » quand la machine tombe en panne

- **Statut :** Accepté ; partiellement remplacé par 0060
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0043 (l'agent ne touche pas aux machines ; le plan ne connaît que l'opération), ADR 0013 et 0026 (un lot en cours ne bouge jamais)
- **Complète :** ADR 0016 et 0019 (états d'une carte, durées), ADR 0038 (planificateur), ADR 0039 (lot de changements)

## Contexte
Une machine avait un nom et une opération, sans ouvrière. Le plan pouvait donc donner du travail à trois ouvrières pour deux machines, et une panne laissait son lot à celle qui ne pouvait plus le finir. La porteuse du projet a demandé le 25 décembre 2026 que l'assistant tienne compte des machines, place une ouvrière sur une machine, et qu'une panne la note « Sans tâche » et rende ses lots à « À faire ». Règles validées le même jour.

## Décision
- **Placement :** une ouvrière au plus par machine, une machine au plus par ouvrière. La machine est en marche et l'ouvrière sait faire son travail. Il dure jusqu'à ce que la propriétaire le change ; un savoir-faire retiré ou une machine retirée y met fin.
- **Plan :** une ouvrière placée ne reçoit que le travail de sa machine. Dès qu'une ouvrière **présente** est placée sur une machine d'un travail, ce travail ne va qu'à celles qui y sont placées. Personne de placé : rien ne change. Son lot en cours ou en pause lui reste. Le vérificateur contrôle ces règles.
- **Panne :** l'ouvrière quitte la machine. Son lot en cours et ses lots en pause sur ce travail redeviennent « à faire » ; ses autres cartes, et la suite de leurs lots, sortent du plan suivi. Un travail commencé sans cette machine n'est pas interrompu.
- **Temps :** le lot en cours est arrêté par un pointage `card_stop`, que seule une panne crée. Le temps travaillé compte dans la durée du lot, même si une autre le finit.
- **« Sans tâche » est calculé** : présente, sans lot en cours ni lot suivant dans le plan suivi. Montré à la propriétaire seulement, jamais au grand écran, ni compté ni gardé : ce n'est pas une évaluation (ADR 0024).
- **Rien n'est redonné tout seul :** la propriétaire place l'ouvrière ailleurs ou revoit le plan. Une machine réparée revient sans ouvrière.
- **Plan suivi :** la panne crée un nouveau plan suivi sans ces cartes ; l'ancien reste intact, pour pouvoir annuler.
- **Assistant :** il lit les machines (`list_machines`) et propose, dans le lot de changements, de placer une ouvrière ou de noter une panne ou une remise en marche. La propriétaire valide, et peut annuler en bloc. Il ne crée ni ne retire de machine et ne reçoit que des codes d'ouvrières.
- Inchangé : une panne arrête l'opération seulement si aucune autre machine ne la fait (ADR 0043).

## Alternatives rejetées
- **Laisser le lot en cours à l'ouvrière :** il resterait bloqué chez quelqu'un qui ne peut plus le finir.
- **Refaire le plan tout seul après une panne :** la propriétaire décide (ADR 0038).
- **Enregistrer « Sans tâche » :** une seconde vérité à garder d'accord avec le plan et les pointages.
- **Réserver le travail aussi pour une ouvrière placée mais absente :** son absence arrêterait le travail de toutes.
- **Un outil à part pour le placement :** deux cartes à valider pour une seule phrase ; le lot de changements existe déjà.

## Conséquences
- Migration 0019 : `machine.worker_id`, unique.
- Un lot repris après une panne a une durée mesurée qui mêle deux ouvrières ; la médiane par opération n'en dépend pas.
- Un lot de changements validé avant la panne ne s'annule plus en bloc : le plan suivi a changé.
- La consigne de l'assistant change : eval réelle avant la fusion de sa PR.
