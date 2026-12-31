# ADR 0026 : Un blocage déclaré par la propriétaire retient les cartes dans le plan

- **Statut :** Accepté ; partiellement remplacé par 0038 et 0056
- **Date :** 2026-12-12
- **Complète :** ADR 0013 (vérification du plan), ADR 0024 (blocages et leur cause)
- **Modifié par :** ADR 0045 (plus d'écran Soucis), ADR 0056 (lot en cours après une panne)

## Contexte
Le vérificateur refuse qu'une carte reste non affectée quand une ouvrière présente a la compétence. Une machine en panne ne pouvait donc pas entrer dans un plan : l'agent devait affecter un lot impossible à faire, ou voir son plan refusé.

## Décision
- La **propriétaire** déclare un blocage et le lève, à l'écran « Blocages ». L'agent ne peut ni le déclarer ni le lever ; plus tard, il pourra le proposer dans le chat (ADR 0025).
- Un blocage porte sur **une opération entière** (machine) ou sur **une carte** (matière, consigne), avec une cause : machine, matière, consigne, autre. L'absence vient du pointage et ne se déclare pas.
- L'agent reçoit la cause sur la carte (`blocked`). Le vérificateur l'impose : une carte bloquée n'est jamais affectée et doit figurer dans les non affectées. Sans blocage déclaré, une carte ne peut toujours pas être retenue.
- Une carte déjà **en cours** chez une ouvrière présente lui reste. Une carte en pause et bloquée attend.
- Le plan validé ne change pas tout seul : la propriétaire replanifie. Le grand écran saute une carte bloquée, sans montrer la cause.
- Ouverture et levée sont tracées au journal.

## Alternatives rejetées
- **L'agent retient une carte et donne sa raison :** le code ne pourrait pas distinguer une vraie panne d'un lot oublié.
- **La carte reste affectée, avec une alerte :** l'ouvrière verrait comme prochain lot un travail impossible.
- **Table des machines :** hors périmètre (ADR 0024).
- **Replanifier automatiquement :** un appel payant à chaque déclaration, sans demande de la propriétaire.

## Conséquences
- Nouvelle table `blockage` (migration 0007). Les anciennes traces restent rejouables : `blocked` est facultatif.
- Le pointage n'est pas bloqué : une ouvrière peut commencer une carte bloquée si la machine remarche avant la levée.
- La consigne de l'agent change : l'eval réelle est à passer avant la fusion.
