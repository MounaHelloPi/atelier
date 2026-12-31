# ADR 0042 : Écrans épurés, travail choisi par la propriétaire, lots laissés en attente

- **Statut :** Accepté ; partiellement remplacé par 0058
- **Date :** 2026-12-23
- **Complète :** ADR 0013 et 0038 (vérification et construction du plan), ADR 0027 (htmx), ADR 0032 (style)
- **Remplace en partie :** ADR 0027 (glisser-déposer écarté), ADR 0031 (l'accueil ne montre plus les quatre étapes)

## Contexte
L'accueil comptait 29 éléments cliquables et le menu 11 entrées ; le plan prenait 4,4 écrans de téléphone (mesures du 23 décembre 2026, semaine de démo). La porteuse du projet veut des pages non encombrées, sans hésitation sur l'endroit où cliquer, un plan fait à partir de lots et de commandes entières, par glisser-déposer ou par clic, et une colonne pour les lots sans ouvrière. Elle a validé la maquette le 23 décembre 2026.

## Décision
### Écrans
- **Une question et un seul bouton plein par écran.** Le menu a cinq entrées : Accueil, À faire, Planifier, Assistant, Plus. « Plus » range tout le reste ; aucun écran n'est retiré.
- « Préparer ma journée » (ADR 0031) garde ses écrans, ouverts depuis « Plus ». L'accueil pose la question qui correspond à l'état de la journée.

### Travail du jour
- La propriétaire peut choisir le travail d'une journée : des commandes entières ou certains lots, dans son ordre. Ce choix est enregistré, vaut pour ce jour seulement, et passe avant l'ordre des règles. Sans choix, le plan prend tout, comme avant.
- Le choix fait partie de la photo de l'atelier : tous les plans construits par le code le respectent (écran, urgence, sortie sans retour, assistant), et une décision se rejoue à l'identique.

### Lots en attente
- **Un lot faisable peut rester sans ouvrière si la propriétaire l'a voulu** : pas choisi pour ce jour, ou remis dans « Sans ouvrière ». Le plan le note (`held`) ; le vérificateur l'accepte et le lot reste visible, avec sa raison.
- Une carte absente du plan, ou laissée de côté sans cette marque, reste refusée (`forgotten`). L'agent ne peut pas poser la marque. Les autres vérifications ne changent pas.

### Glisser-déposer
- Un petit fichier JavaScript du dépôt, sans bibliothèque ni compilation, ajoute le glisser et les boutons + et −. Il envoie les mêmes formulaires que le clic : **tout se fait aussi sans JavaScript**, au clavier et au téléphone.

## Alternatives rejetées
- **Garder le refus d'un lot oublié et afficher la colonne en lecture seule :** la propriétaire ne pourrait pas laisser un lot attendre.
- **Bibliothèque de glisser-déposer (SortableJS) :** une dépendance de plus pour une centaine de lignes.
- **Glisser natif de HTML5 :** peu fiable à la souris pendant les essais de la maquette, absent des écrans tactiles.
- **Garder le choix dans la page :** perdu en changeant d'écran, et ignoré par le plan refait après une urgence ou une sortie.

## Conséquences
- Une ouvrière peut manquer de travail alors qu'un lot attend : l'outil le montre, il ne l'empêche plus.
- Une table de plus et une migration.
