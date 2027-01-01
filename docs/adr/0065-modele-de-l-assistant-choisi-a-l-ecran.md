# ADR 0065 : La propriétaire choisit le modèle de l'assistant dans « Paramètres »

- **Statut :** Accepté ; partiellement remplacé par 0071
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0013 (modèle fixé par le réglage, tout changement précédé d'une eval) et ADR 0063 (Claude toujours essayé en premier)

## Contexte
Le modèle se réglait par la variable `ATELIER_AGENT_MODEL`, au démarrage. Depuis l'ADR 0063, le métier ne dépend plus du fournisseur. La porteuse du projet a demandé le 25 décembre 2026 de pouvoir choisir le modèle à l'écran, parmi ceux qui sont disponibles.

## Décision
- « Paramètres » liste les modèles dont la clé est donnée : quatre modèles Claude, celui de `ATELIER_AGENT_MODEL` s'il est différent, et les secours gratuits. Un clic suffit ; le choix sert dès la demande suivante, sans redémarrer.
- Le modèle choisi est essayé en premier, puis celui de `ATELIER_AGENT_MODEL`, puis les secours. Sans choix, rien ne change. Si la clé du modèle choisi disparaît, le choix est ignoré.
- Le choix est enregistré en base et tracé au journal.
- Un modèle sans eval réelle acceptée porte la mention « pas encore vérifié ». Il reste utilisable : la propriétaire valide chaque carte, et les contrôles du code ne changent pas. La liste des modèles vérifiés est dans le code (`CHECKED`, `llm/providers.py`), complétée après chaque eval acceptée.

## Alternatives rejetées
- **N'offrir que les modèles déjà vérifiés :** un seul aujourd'hui, donc aucun choix.
- **Demander la liste à chaque fournisseur :** des dizaines de modèles, un appel réseau pour ouvrir l'écran, et ni nom clair ni tarif.
- **Saisir le nom d'un modèle :** une faute de frappe arrêterait l'assistant.

## Conséquences
- Un modèle gratuit choisi reçoit toutes les demandes, pas seulement en cas de panne : données fictives seulement (ADR 0063).
- S'il ne répond pas, Claude prend le relais, et ces demandes sont payantes.
- Un nouveau modèle Claude s'ajoute dans le code, avec son nom et son tarif.
