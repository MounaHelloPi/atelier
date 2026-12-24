# ADR 0041 : L'agent propose des critères que le planificateur connaît, le code écrit la règle

- **Statut :** Remplacé par l'ADR 0053 à sa fusion ; avant : Accepté
- **Date :** 2026-12-22
- **Remplace en partie :** ADR 0036 (texte libre des règles et bonne réponse du cas écrits par l'agent)
- **Complète :** ADR 0035, 0037 et 0038

## Contexte
Depuis l'ADR 0038, le code construit le plan à partir de critères connus ; une ligne inconnue de `regles.txt` arrête la planification. L'agent, lui, proposait encore des règles en texte libre : une proposition adoptée pouvait bloquer l'atelier, et rien ne disait si elle changeait les plans. De plus, les seuls critères connus ne laissaient qu'une règle possible, l'échéance avant l'urgence, que l'eval refuse. La boucle ne pouvait donc jamais aboutir.

## Décision
- **L'agent rend une liste de critères** (`criteria`), pas des phrases. Le code en écrit le texte (`render_rules`), que `parse_rules` relit à l'identique. Critère inconnu, en double ou manquant : proposition refusée avant toute PR.
- **Un critère facultatif de plus dans le planificateur, `same_worker` :** l'étape suivante d'un lot reste à l'ouvrière de l'étape précédente, si elle est présente et compétente ; si la carte finirait alors après l'échéance, elle va à celle qui la finit le plus tôt. **Il n'est pas en service :** il ne s'applique que si sa ligne est dans `regles.txt`, qui ne change pas ici.
- **Vérifications par le planificateur, sans appel au modèle :** le cas proposé échoue avec les règles actuelles et passe avec les nouvelles ; tous les cas de plan existants passent encore ; les nouvelles règles retrouvent plus de corrections de la semaine que les actuelles. La bonne réponse du cas est calculée par le code.
- **`adopter` refait ces vérifications**, et exige toujours l'eval réelle acceptée (ADR 0037).
- **Pseudonymes OUV01, OUV02… :** C01 à C06 sont les vrais codes de la semaine de démo ; toute proposition y était refusée.
- **`python -m tools.apprentissage demonstration`** joue la boucle sur la semaine de démo, en mémoire. Corrections et réponse de l'agent simulées, et annoncées comme telles.
- **Inchangé :** aucune règle modifiée automatiquement, aucun profil d'ouvrière. `same_worker` décrit un lot : la photo dit qui a fait son étape précédente, sans durée ni total.

## Alternatives rejetées
- **Garder le texte libre et le faire lire par `parse_rules` :** l'agent devrait deviner la phrase exacte ; plus de refus, plus de tokens.
- **Aucun critère nouveau :** la boucle n'aurait jamais de proposition acceptable.
- **Adoption sans eval réelle, puisque le code planifie :** l'agent lit encore ces règles pour les imprévus de l'écran Soucis. À revoir quand il ne planifiera plus rien.

## Conséquences
- L'agent ne peut pas inventer une règle : une habitude qu'aucun critère ne suit est expliquée (`rule_found=false`) et demande du code.
- Garder le lot dans les mêmes mains répartit moins bien la charge : voir la file la plus longue dans la démonstration.
- L'agent des imprévus ne reçoit pas qui a fait une étape déjà finie : ses consignes et ses données ne changent pas sans eval réelle.
