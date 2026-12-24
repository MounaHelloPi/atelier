# ADR 0035 : L'agent apprend des écarts entre plan proposé et plan validé, par PR seulement

- **Statut :** Remplacé par l'ADR 0053 à sa fusion ; avant : Accepté (21 décembre 2026, PR 102 fusionnée)
- **Date :** 2026-12-21
- **Complète :** ADR 0013 (un seul agent), ADR 0016 (journal), ADR 0022 (aucun prénom dans un texte libre), ADR 0024 (aucune évaluation individuelle, règles modifiées dans le dépôt)

## Contexte
Chaque plan de l'agent est tracé au journal (`plan.decision` : photo de l'atelier, proposition, violations), comme chaque changement d'affectation de la propriétaire (`plan.assignment_changed`), chaque validation (`plan.validated`), chaque refus (`plan.rejected`) et chaque plan devenu invalide (`plan.invalidated`). Aujourd'hui, le seul apprentissage est la médiane des durées après 5 lots. Les corrections de la propriétaire ne servent à rien ensuite : si elle déplace chaque matin la finition vers l'ouvrière qui a fait l'assemblage, l'agent ne le saura jamais.

Décision de la porteuse du projet (21 décembre 2026) : lancer un moteur d'auto-apprentissage en deux temps, sous les garde-fous des invariants (`CLAUDE.md`).

## Décision

### 1. Rapport hebdomadaire des écarts, calculé par le code
- `atelier.planning.learning` lit le journal seul (aucune table, aucune migration) et compare, pour chaque décision de l'agent de la semaine, le plan proposé au plan finalement validé.
- **Issue de chaque décision :** validé tel quel, validé après changements, refusé par la propriétaire, devenu invalide (l'atelier a bougé), sans suite (remplacé ou encore en attente), refusé par le vérificateur (avec ses codes de violation), panne du modèle.
- **Type de chaque changement de la propriétaire :** carte donnée à une autre ouvrière, carte gardée mais déplacée dans la file, carte non affectée par l'agent puis placée.
- Regroupement par type, puis par opération (ou coupe, retouche). **Jamais par ouvrière :** le rapport ne contient aucun code ni prénom d'ouvrière, aucun total par personne (ADR 0024).
- `python -m tools.apprentissage --semaine 2026-W51` écrit le rapport en Markdown. Aucun appel au modèle.

### 2. Motif facultatif d'un changement d'affectation
- Sous « Changer l'affectation », un champ libre facultatif « Pourquoi ? », 200 caractères au plus.
- Un prénom (même contrôle que les imprévus, ADR 0022) ou un code d'ouvrière dans le motif fait refuser le changement, sans rien enregistrer : le motif décrit la carte ou l'atelier, jamais une personne, et pourra être lu par l'agent à l'étape suivante.
- Le motif est tracé dans `plan.assignment_changed` (`reason`), jamais affiché au grand écran.

### 3. Étape suivante (autre PR, plan à valider)
L'agent lit le rapport (jamais le journal brut, jamais un nom) et propose **une règle en français et un cas d'eval** tirés des écarts. La proposition est un fichier dans le dépôt, ouverte en PR : la règle n'entre en service qu'après l'eval et la fusion par la porteuse du projet.

### 4. Garde-fous
- **Aucune règle ne change automatiquement.** Les règles ne changent que dans le dépôt, après l'eval (ADR 0024).
- **Aucun profil d'ouvrière :** ni rendement, ni classement, ni préférence par personne. Un écart décrit une carte et une opération, pas une ouvrière.
- Les calculs (comptes, regroupements) sont faits par le code, pas par le modèle.

## Alternatives rejetées
- **Apprentissage automatique en continu** (règles ou poids ajustés seuls) : contraire à « la propriétaire décide » et à l'eval avant fusion.
- **Liste fermée de motifs** (urgence, charge, continuité…) : regroupement plus simple, mais c'est une règle métier à fixer par la propriétaire ; le champ libre suffit pour la première étape et la liste pourra en sortir.
- **Écarts par ouvrière** (« A1 reçoit souvent la finition ») : plus précis pour l'agent, mais c'est un profil individuel, interdit (ADR 0024).
- **Nouvelle table des écarts :** le journal contient déjà tout ; une table serait une copie à tenir à jour.

## Conséquences
- Un champ de plus sur la carte du plan, facultatif.
- Les plans faits à la main et ceux du mode démo (sans décision de l'agent) n'entrent pas dans le rapport.
- Le rapport ne vaut que par le nombre de plans : en démo, une semaine fictive en donne peu.
