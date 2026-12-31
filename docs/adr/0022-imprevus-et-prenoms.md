# ADR 0022 : Imprévus en texte libre envoyés au modèle, prénoms refusés avant l'envoi

- **Statut :** Accepté ; partiellement remplacé par 0062
- **Date :** 2026-12-10
- **Complète :** ADR 0013
- **Modifié par :** ADR 0045 (plus d'écran Soucis)

## Contexte
L'étape 2 prévoit que la propriétaire signale un imprévu en texte libre ; l'agent le reformule, demande ce qui manque, puis propose un plan (SPEC §4 « Suivi »). Un texte libre peut contenir un prénom, alors que l'agent ne doit recevoir que des codes d'ouvrières (invariant de `CLAUDE.md`). Un rappel à l'écran ne suffit pas.

## Décision
- **Même agent, autre tâche :** la lecture d'un imprévu réutilise la boucle d'outils du plan (outils en lecture seule sur la photo de l'atelier) avec un outil de sortie `submit_incident` (reformulation, au plus trois questions), validé par Pydantic. L'agent n'écrit rien et ne propose pas de plan à cette étape.
- **Prénoms :** avant tout envoi au modèle, le code compare le texte (imprévu ou réponse) aux prénoms de toutes les ouvrières, sans tenir compte de la casse, des accents ni des tirets ; un prénom de plusieurs mots doit apparaître en entier. S'il en trouve un, l'envoi est refusé, rien n'est enregistré, et l'écran demande d'utiliser le code. Rien n'est remplacé automatiquement.
- **Un seul échange :** la propriétaire répond une fois à toutes les questions ; la réponse passe le même contrôle. Le plan est ensuite demandé à l'agent avec l'imprévu reformulé, les questions et la réponse ; il est vérifié par le code et validé par elle comme tout plan.
- **Trace :** saisie, lecture (entrée, photo, sortie, tokens, transcription), réponse et décision du plan (avec l'imprévu à l'origine) sont dans le journal ; la lecture est rejouable.
- **Journée à compléter :** cochée à la saisie ou plus tard ; sans effet en démo, l'évaluation étant retirée (ADR 0024).
- Chaque appel au modèle se fait hors transaction, comme pour le plan.

## Alternatives rejetées
- Remplacer automatiquement les prénoms par les codes : une erreur de remplacement enverrait un nom ou changerait le sens ; la propriétaire corrige elle-même.
- Rappel à l'écran seul : ne garantit rien.
- Un second agent dédié aux imprévus : contraire à l'ADR 0013 (un seul agent).
- Questions et réponses sans limite : coût et durée non bornés ; un échange suffit pour la démo.

## Conséquences
Un prénom qui est aussi un mot courant bloque un texte qui ne parle pas de la personne : la propriétaire reformule. Les prénoms de personnes qui ne sont pas des ouvrières (clientes, fournisseurs) ne sont pas détectés : le rappel à l'écran reste nécessaire. La consigne de lecture des imprévus est nouvelle : à couvrir par l'eval (étape 3).
