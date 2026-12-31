# ADR 0021 : Reprise d'un lot en pause par une autre ouvrière, sortie en cours de journée

- **Statut :** Accepté ; plan après 30 minutes fait par le code (0038)
- **Date :** 2026-12-10
- **Complète :** ADR 0013, ADR 0019

## Contexte
L'ADR 0019 met en pause le lot en cours au départ et le réserve à son ouvrière ; la reprise par une autre était renvoyée à l'étape 2. L'étape 2 (plan validé le 10 décembre 2026) traite l'absence et la sortie en cours de journée : un lot ne doit pas rester bloqué parce que son ouvrière n'est pas là.

## Décision
- **Absente** = aucune arrivée pointée ce jour de l'atelier. Aucune saisie d'absence ; l'absence justifiée relève de l'étape 4.
- **Plan :** un lot en pause dont la titulaire est présente lui reste, avant ses cartes à faire (inchangé). Si elle est absente, le plan peut l'affecter à une autre ouvrière présente et compétente, ou le laisser non affecté.
- **Pointage :** la titulaire reprend toujours son lot. Une autre ouvrière le reprend seulement si la titulaire est absente **et** que le plan **validé** le lui affecte. Un plan seulement proposé ne suffit pas.
- **Durée :** la durée d'un lot reste la somme des intervalles travaillés, quelle que soit l'ouvrière ; la fin de lot revient à celle qui l'a repris.
- **Replanifier :** dès qu'un plan est suivi, le bouton de l'écran du plan devient « Replanifier » ; le nouveau plan est proposé et validé comme les autres.
- **Sortie (tâche 2.2) :** l'ouvrière pointe sa sortie et son retour, sans motif. Pendant la sortie, elle compte comme absente pour le plan ; son lot en cours passe en pause à la sortie et redémarre seul au retour s'il lui est encore affecté. Après 30 minutes sans retour (réglable), une tâche de fond de l'application demande un plan à l'agent, sauf si un plan attend déjà la validation ; il reste à valider par la propriétaire.

## Alternatives rejetées
- Reprise libre par toute ouvrière présente : le lot changerait de main sans décision de la propriétaire.
- Reprise dès que le plan validé l'affecte, même si la titulaire est là : un ancien plan pourrait retirer son lot à une ouvrière présente.
- Planificateur externe (`apscheduler`) pour les 30 minutes : une tâche `asyncio` dans l'application suffit pour un poste local ; `apscheduler` est retiré.

## Conséquences
Le vérificateur accepte un lot en pause réaffecté si sa titulaire est absente. Le grand écran montre un lot en pause comme lot suivant de l'ouvrière qui peut le reprendre. Un lot resté « en cours » parce que le départ n'a pas été pointé ne peut toujours pas être repris : la propriétaire corrige le pointage (tâche 2.4), le lot passe alors en pause. La consigne de l'agent change : à couvrir par l'eval (étape 3).
