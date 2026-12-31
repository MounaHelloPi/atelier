# ADR 0013 : Un seul agent qui construit le plan, vérifié par le code, validé par la propriétaire

- **Statut :** Accepté ; partiellement remplacé par 0024 (règles modifiables à l'écran, évaluation), 0038 (construction du plan), 0056 (lot en cours après une panne), 0063 et 0065 (fournisseur et choix du modèle)
- **Date :** 2026-11-30
- **Remplace :** ADR 0003

## Contexte
L'ADR 0003 prévoyait sept agents et un routage sur trois modèles, et `CLAUDE.md` imposait une planification calculée par le code. Pour un atelier de 12 personnes, un seul agent suffit ; l'objectif est que personne n'ait à réfléchir à quoi faire maintenant, avec des règles de priorité que la propriétaire peut modifier sans coder.

## Décision
- **Un seul agent**, SDK Anthropic direct, sans framework d'orchestration. Outils à droits limités, entrées et sorties validées par Pydantic. Il n'écrit jamais en base.
- **Modèle :** Sonnet 5.5, configurable, version fixée. Tout changement de modèle ou de version relance l'eval.
- **Le plan :** l'agent le construit à partir de règles rédigées en français, stockées et modifiables à l'écran :
  1. commande urgente d'abord ;
  2. puis échéance la plus proche ;
  3. ouvrière compétente la moins occupée ;
  4. si l'échéance est menacée, la plus rapide ;
  5. si les délais sont impossibles, alerter, ne pas réorganiser en silence.
- **Le code vérifie** chaque plan : aucune absente affectée, compétence requise, ordre des opérations, aucun lot oublié ni en double, lot en cours non déplacé (sauf ouvrière absente ou sortie). Un plan refusé n'est jamais affiché.
- **La propriétaire valide** chaque plan et chaque mise à jour, en voyant ce qui change ; elle peut changer une affectation. En attente : l'ancien plan reste suivi, alerte visible. Modèle en panne : réaffectation à la main.
- Les calculs (totaux, durées, médianes, évaluation) restent en code.
- Le modèle ne reçoit que des codes d'ouvrières, jamais de nom.
- Limite d'étapes par appel, tokens relevés par appel, plafond de dépense et alertes configurés hors du dépôt.
- Chaque décision de l'agent est tracée et rejouable. Les tests automatisés n'appellent jamais le vrai modèle.

## Alternatives rejetées
- Sept agents et routage sur trois modèles : complexité sans besoin à cette taille.
- Planification entièrement en code : règles non modifiables par la propriétaire sans développeur.
- Framework d'orchestration : abstraction inutile.

## Conséquences
L'invariant « planification calculée par le code » de `CLAUDE.md` devient « l'agent construit le plan, le code le vérifie, la propriétaire le valide ». Toute règle modifiée passe l'eval (étape 3) avant activation.
