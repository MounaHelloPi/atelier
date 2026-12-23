# ADR 0028 : Pièces abîmées notées avant l'envoi

- **Statut :** Accepté
- **Date :** 2026-12-12
- **Complète :** ADR 0016 (ordres et cartes), ADR 0018 (envois), ADR 0024 (un seul type de défaut)

## Contexte
Toute pièce dont le lot a fini la dernière opération partait en stock. Rien ne permettait de retenir une pièce abîmée. La porteuse du projet a validé les règles le 12 décembre 2026.

## Décision
- Le contrôle se fait sur les **pièces prêtes**, juste avant l'envoi. Sans saisie, une pièce prête est bonne.
- La propriétaire note, par variante, combien de pièces sont **à retoucher** et combien sont **à jeter**. Ni classe, ni seuil, ni motif.
- Une pièce notée n'est jamais proposée à l'envoi. L'avancement de la commande ne compte que les pièces bonnes.
- Une pièce jetée n'est pas refabriquée : l'ordre se termine sans elle et l'écran affiche combien il en manque.
- Une pièce à retoucher empêche l'ordre de se terminer. La carte de retouche est la tâche 4.2.
- Table `defect` : ordre, variante, deux quantités. **Aucun lien vers une ouvrière, une carte ou un lot** (ADR 0024).
- Le formulaire renvoie le nombre de pièces prêtes affiché. S'il a changé, la saisie est refusée : un double clic ne compte pas deux fois.

## Alternatives rejetées
- **Contrôle obligatoire avant chaque envoi :** une étape de plus même quand tout est bon.
- **Défaut rattaché au lot ou à la carte :** permettrait de remonter à une ouvrière.
- **Diminuer la quantité du lot :** on perdrait ce qui a vraiment été produit, et les durées par pièce seraient fausses.
- **Refabrication automatique :** décision de la propriétaire, avec tissu et délai que l'outil ne connaît pas.

## Conséquences
- Migration 0010.
- Une pièce déjà envoyée ne peut plus être notée : la boutique l'a reçue.
- Une erreur de saisie ne se corrige pas encore à l'écran (`docs/A-FAIRE.md`).
