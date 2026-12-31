# ADR 0003 : Agents avec le SDK Anthropic direct, droits limités

- **Statut :** Remplacé par 0013
- **Date :** 2026-11-23

## Contexte
Sept agents proposent, préparent et signalent. Les décisions critiques restent humaines.

## Décision
SDK Anthropic direct, appel d'outils, sorties structurées validées par Pydantic. Un agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités. Il ne reçoit que des identifiants anonymes d'ouvrières. Routage des modèles : Haiku 5.5 pour les tâches simples, Sonnet 5.5 par défaut, Opus 5.5 pour les synthèses rares. Calculs en code. Journal du coût par appel (modèle, tokens, lot).

## Alternatives rejetées
LangChain : abstraction non nécessaire. Accès direct des agents à la base : risque d'écriture non contrôlée.

## Conséquences
Chaque fonction d'agent est testable sans appel au modèle. Toute règle modifiée est testée sur des cas passés.
