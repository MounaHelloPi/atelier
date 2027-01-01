# ADR 0061 : Le temps prévu de chaque ouvrière est montré à la propriétaire

- **Statut :** Accepté ; un lot commencé compte pour ce qui reste (0070)
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0024 et 0027 (ni total, ni durée, ni charge par ouvrière dans le plan)

## Contexte
Le planificateur additionne déjà les temps estimés des lots et donne le suivant à celle qui peut le commencer le plus tôt, mais l'écran ne le montrait pas. La porteuse du projet a demandé le 25 décembre 2026 que le total des lots par ouvrière compte, a choisi de l'afficher pour elle seule, et a donné la durée d'une journée : 7 h 30, sans les pauses.

## Décision
- Dans le plan (« Plan du jour »), chaque lot montre son temps estimé, et chaque ouvrière le total de ses lots pas encore finis.
- Au-delà de 7 h 30, l'écran dit « Plus d'une journée ». Rien n'est refusé : le plan couvre tout le travail ouvert, parfois sur plusieurs jours.
- Le temps est le même pour toutes (ADR 0024) : la fiche, puis la médiane après 5 lots. Jamais comparé au temps réel, jamais au grand écran ni au pointage, jamais donné à l'assistant.
- La durée d'une journée est écrite à un seul endroit, `WORKDAY_MINUTES` dans `planning/planner.py`.

## Alternatives rejetées
- **Laisser sans ouvrière ce qui dépasse 7 h 30 :** du travail faisable paraîtrait bloqué.
- **Un classement ou un graphique des totaux :** ce serait comparer les ouvrières.

## Conséquences
- Un lot commencé compte pour son temps entier : le reste n'est pas connu.
- Les jours travaillés ne sont pas connus : l'alerte de retard d'une commande ne change pas.
