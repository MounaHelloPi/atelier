# ADR 0039 : L'agent propose un lot de changements, simulé puis appliqué après validation

- **Statut :** Accepté ; partiellement remplacé par 0067 (annulation d'une commande)
- **Date :** 2026-12-22
- **Complète :** ADR 0025 (chat), ADR 0038 (le code construit le plan)
- **Remplace en partie :** ADR 0023 (aucun outil de pointage pour l'agent)

## Contexte
Une phrase de la propriétaire porte souvent plusieurs faits : « la brodeuse est partie, reporte ses lots, et ajoute une commande urgente ». Aujourd'hui, le chat ne prépare qu'une carte par réponse et ne sait déclarer ni un départ, ni un blocage, ni une urgence sur une commande existante. L'ADR 0023 interdit tout outil de pointage à l'agent. Démarche validée par la porteuse du projet le 22 décembre 2026.

## Décision
- **Proposer et appliquer sont séparés.** L'agent n'a que des outils « proposer » : ils simulent et n'écrivent rien. « Appliquer » n'est pas un outil : c'est la validation de la propriétaire, exécutée par le code.
- **Un seul lot par demande :** les faits compris, le nouveau plan calculé par le code et les **effets de bord** (départ enregistré, lot mis en pause, variantes ajoutées, commandes retardées). La propriétaire valide ou refuse le tout, et peut demander un autre plan.
- **Annulable en bloc**, tant qu'aucune carte concernée n'a avancé depuis. Rien n'est effacé : l'annulation s'ajoute au journal.
- **Ce que l'annulation défait :** le pointage est annulé, comme une correction, et un retour de sortie peut l'être aussi (complète l'ADR 0023) ; l'urgence et les blocages reviennent ; une commande ajoutée passe à l'état **« annulé »**, nouvel état final possible seulement avant sa première coupe (complète l'ADR 0016) ; ses références restent. Le plan d'avant revient s'il passe encore la vérification, sinon le code en propose un nouveau. Un autre plan validé depuis empêche l'annulation.
- **Proposition périmée :** si l'atelier a changé entre la proposition et la validation, rien n'est appliqué ; le plan est recalculé et montré de nouveau.
- **Rien n'est deviné :** ce qui manque ou reste ambigu est demandé, et les totaux compris sont affichés (« 5 × 3 couleurs = 15 pièces »).
- **Présence :** l'agent peut proposer un **départ ou une arrivée à l'heure actuelle**, désigné par un code. Corriger une heure passée ou annuler un pointage lui reste interdit (ADR 0023).
- **Interdits dans le code, pas seulement dans la consigne :** aucun outil pour les règles, les heures passées, les notes ou les profils ; les schémas refusent tout champ en plus.
- **L'agent reçoit les faits récents :** les changements faits par formulaire depuis son dernier message lui sont transmis, sinon il croit encore en panne une machine déjà réparée (vu en simulation).
- **Journal :** demande, outils appelés, proposition, décision et annulation.

## Alternatives rejetées
- **Une carte par changement :** l'atelier passerait par des états intermédiaires, avec un plan recalculé à chaque fois.
- **L'agent applique, la propriétaire annule :** contraire à « il propose, la propriétaire décide ».
- **Toute correction de pointage par l'agent :** une heure passée change les durées et la médiane ; elle demande un motif et la main de la propriétaire.

## Conséquences
- La consigne du chat change : eval réelle à passer avant la fusion de la PR de l'agent, donc crédit API nécessaire.
- Un fait que le code ne sait pas représenter (« elle partira à 14 h ») est refusé clairement, pas ignoré.
