# ADR 0038 : Le code construit le plan, l'agent traduit le texte libre

- **Statut :** Accepté
- **Date :** 2026-12-22
- **Remplace en partie :** ADR 0013 (construction du plan par l'agent), ADR 0025 (formulaires réservés aux pannes), ADR 0026 (pas de nouveau plan automatique, par économie)
- **Complète :** ADR 0036 et 0037 (règles et apprentissage), ADR 0039 (propositions de l'agent)

## Contexte
Aujourd'hui, chaque plan est un appel au modèle : sans clé ni crédit, « Replanifier » échoue. Or les règles de priorité sont simples et le code sait déjà vérifier un plan. Décision de la porteuse du projet (22 décembre 2026) : l'atelier est un outil de gestion déterministe, autonome avec ses formulaires ; l'agent sert à saisir en texte libre et passe par le même code. C'est ce qui est démontré le 15 janvier 2027. Une journée chargée simulée (tokens estimés, un seul essai, aucun appel réel) coûte environ trois fois moins ainsi.

## Décision
- **Le code construit chaque plan** (`atelier.planning.planner`), à partir de la même photo de l'atelier et avec le même vérificateur qu'avant. Un plan refusé n'est jamais affiché.
- **La propriétaire valide toujours** : le bouton « Replanifier » propose, il n'applique pas.
- **Règles :** le code lit `regles.txt`. Chaque ligne doit correspondre à un critère connu ; l'ordre des deux premières (urgence, échéance) donne la priorité des cartes. Une ligne inconnue, en double ou manquante est une **erreur affichée** : aucun plan n'est calculé avec des règles à moitié comprises.
- **Sens des règles pour le code :**
  1. commande urgente d'abord, puis échéance la plus proche ; à égalité, la coupe avant les lots. Les cartes en cours et en pause gardent leur place (ADR 0019) ;
  2. ouvrière compétente la moins occupée : celle qui a le moins de minutes devant elle ;
  3. « la plus rapide » : celle qui peut **finir la carte le plus tôt**. Le temps estimé est le même pour toutes (ADR 0024) : c'est donc toujours la moins occupée, et cette règle est déjà tenue par la précédente. Aucune vitesse par ouvrière n'est mesurée ;
  4. délai impossible : une alerte, sans changer l'ordre.
- **Formulaires au même rang que le chat.** Rendre une commande urgente, corriger une présence et replanifier se font sans agent.
- **Apprentissage (ADR 0035 à 0037) :** les plans du code entrent dans le rapport des écarts. Une règle proposée doit être lisible par le code ; un critère nouveau demande du code, donc une PR.
- **Inchangé :** un seul agent, codes d'ouvrières seulement, aucune règle modifiée automatiquement, aucun profil d'ouvrière, chaque décision tracée et rejouable.

## Alternatives rejetées
- **Garder l'agent comme planificateur et le code en secours :** deux moteurs pour les mêmes règles, et un coût à chaque plan.
- **Solveur d'optimisation :** dépendance lourde et plan difficile à expliquer, pour 12 personnes.
- **Règles en français interprétées par le modèle à chaque plan :** c'est l'approche remplacée.
- **Ignorer une ligne inconnue des règles :** l'atelier suivrait des règles différentes de celles qui sont écrites.

## Conséquences
- Les cas d'eval de plan deviennent aussi des tests ordinaires, gratuits, lancés en CI.
- Un imprévu en texte libre n'influence plus le plan directement : il doit devenir un fait (départ, blocage, urgence), par formulaire ou par l'agent (ADR 0039). D'ici là, le plan lié à un imprévu reste demandé à l'agent.
- Changer l'ordre de l'urgence et de l'échéance se fait dans le fichier ; inventer une règle demande du code.
- La semaine de démo change : `docs/demo.md` est à revérifier.
