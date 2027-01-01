# ADR 0068 : Une ouvrière se corrige, se retire et se reprend ; un article et une opération se renomment

- **Statut :** Proposé
- **Date :** 2027-01-01
- **Complète :** ADR 0056 (arrêt d'un lot en cours), ADR 0062 (prénoms à la place des codes)

## Contexte
Un prénom mal écrit ne se corrigeait pas, et une ouvrière partie restait dans l'équipe. Un article ou une opération gardait le nom de sa création. Le test des formulaires l'a relevé ; la porteuse du projet a demandé l'ajout le 1er janvier 2027. Le point délicat est l'ouvrière qui part avec du travail commencé ou prévu.

## Décision
- **Retirer une ouvrière ne l'efface pas** (`active` à faux). Ses pointages comptent encore dans les durées, et les anciens plans la citent. Son code ne pointe plus et ne sert à personne d'autre.
- **Au retrait, son travail se libère tout de suite**, comme après une panne de machine : son lot en cours et ses lots en pause redeviennent « à faire », son départ est noté, sa machine d'habitude n'a plus personne, et ses cartes sortent du plan suivi et du plan à valider. Rien n'est redonné tout seul : la propriétaire revoit le plan. L'écran montre ces effets avant de confirmer.
- **Elle peut revenir**, avec son code et son savoir-faire. Sa machine d'habitude se choisit de nouveau.
- **Le prénom d'une ouvrière retirée est libre.** Si une nouvelle le porte, l'ancienne s'affiche avec son code, et l'assistant comprend celle de l'équipe.
- **Un article ou une opération change de nom partout**, anciennes commandes comprises. Les références déjà faites d'un article et le code interne d'une opération ne changent pas.
- Tout est au journal. Pour une ouvrière, le journal ne garde que le code, jamais le prénom.
- L'agent ne reçoit aucun nouvel outil ; ses consignes et ses schémas ne changent pas.

## Alternatives rejetées
- **Effacer l'ouvrière :** les durées mesurées et les anciens plans perdraient leurs pointages.
- **Refuser le retrait tant qu'elle a du travail :** la propriétaire devrait d'abord défaire le plan à la main.
- **Changer aussi les références d'un article :** la boutique connaît les anciennes.

## Conséquences
- Aucune migration : la colonne `active` existait déjà, sans écran pour la changer.
- Les pointages d'une ouvrière retirée ne se corrigent plus ; il faut d'abord la reprendre.
- Supprimer un article ou une opération reste impossible.
