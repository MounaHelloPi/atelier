# ADR 0029 : La retouche est une carte du plan, l'ordre peut être partiellement livré

- **Statut :** Proposé
- **Date :** 2026-12-12
- **Complète :** ADR 0013 (vérification du plan), ADR 0016 (ordres et cartes), ADR 0024 (pas d'évaluation), ADR 0028 (pièces abîmées)

## Contexte
Une pièce notée « à retoucher » restait bloquée : rien ne permettait de la reprendre ni de terminer l'ordre. La porteuse du projet a validé les règles avec le plan de l'étape 4, le 12 décembre 2026.

## Décision
- La **propriétaire** crée la carte de retouche : nombre de pièces, opération à refaire (parmi celles de l'ordre), temps estimé pour toute la carte. Des pièces d'une même variante peuvent aller sur plusieurs cartes.
- La carte entre dans le plan comme un lot, sans étape ni numéro de lot. Toute ouvrière qui connaît l'opération peut la faire. Le vérificateur la contrôle comme les autres : compétence, oubli, blocage.
- Une fois la carte finie au pointage, la propriétaire note combien de pièces sont bonnes à vendre ; les autres sont jetées. Rien ne repart en stock avant cette saisie, acceptée une seule fois.
- Le résultat est rangé par **ordre et variante** (table `rework_result`), jamais par carte. La carte garde seulement la date du contrôle.
- L'ordre passe « partiellement livré » dès qu'un envoi est passé et qu'il reste des pièces à finir, à retoucher ou à envoyer. Contrôle, retouches, envois et plan continuent dans cet état.
- Le temps d'une retouche ne compte pas dans la médiane de l'opération.

## Alternatives rejetées
- **Résultat sur la carte :** avec le pointage, il dirait quelle ouvrière réussit ses retouches (ADR 0024).
- **Carte créée seule dès la saisie des pièces abîmées :** l'outil ne sait ni quelle opération refaire, ni en combien de temps.
- **L'ouvrière note le résultat au pointage :** le contrôle revient à la propriétaire.
- **Repasser par toutes les opérations suivantes :** une seconde carte suffit si la seconde reprise est nécessaire.
- **Dire « retouche » au grand écran :** inutile à toutes ; l'ouvrière le voit au pointage.

## Conséquences
- Migration 0011. Les anciennes traces de plan restent rejouables.
- La consigne de l'agent change et un cas d'eval est ajouté (`20-retouche.yaml`) : eval réelle acceptée le 12 décembre 2026, 44 essais sur 44 (`docs/eval/2026-12-12-retouche.md`).
- Une carte ou un résultat saisi par erreur ne se corrige pas encore à l'écran (`docs/A-FAIRE.md`).
