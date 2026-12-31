# ADR 0030 : Le mode démo joue une semaine fictive et simule la date

- **Statut :** Accepté ; partiellement remplacé par 0049 et 0052
- **Date :** 2026-12-12
- **Complète :** ADR 0017 (démo locale et secours), ADR 0024 (une semaine de données, boutique suspendue)
- **Complété par :** ADR 0044 (mode choisi à l'écran, deux bases)
- **Remplacé en partie par :** ADR 0049 (données de départ), ADR 0052 (plus de date simulée ni de `ATELIER_DEMO_NOW`)

## Contexte
Sur une base vide, la démo commence par vingt minutes de saisie et ne montre ni médiane, ni retouche, ni blocage. L'ADR 0017 prévoit un mode simulé : date simulée et données générées.

## Décision
- `python -m atelier.demo` remplit une base vide avec cinq jours ouvrés, puis la journée de la démo jusqu'à l'heure choisie. Même graine et même date : mêmes données.
- La semaine est **jouée avec les fonctions de l'application** (pointage, coupe, plan vérifié, contrôle, envoi), jamais écrite table par table.
- Les plans viennent d'une règle simple et sont enregistrés comme des plans faits à la main. Aucune décision n'est attribuée à l'agent ; ni le modèle ni la boutique ne sont appelés.
- Une base qui contient déjà une ligne est **refusée**, sans rien écrire.
- `ATELIER_DEMO_NOW` (heure de l'atelier, par exemple `2027-01-15T09:00`) active le mode démo. L'heure part de là et avance normalement, dans tout l'outil, journal compris. Après un redémarrage, elle repart du dernier pointage ou message. Sans cette variable, rien n'est simulé.
- Un bandeau « Mode démo » est affiché sur tous les écrans.
- `compose.demo.yaml` lance ce mode avec sa propre base (volume `atelier-demo`) et la boutique en mémoire.
- `faker` entre dans l'image par l'extra `demo`, version figée. Il ne sert qu'aux prénoms.

## Alternatives rejetées
- **Fichier SQLite tout prêt dans le dépôt :** illisible en revue, à refaire à chaque migration.
- **Écriture directe dans les tables :** plus rapide, mais pourrait montrer un état impossible.
- **Générateur dans `tools/`**, prévu par le plan de l'étape : `tools/` n'est pas dans l'image Docker.
- **Vider la base avant de la remplir :** le journal ne s'efface pas, et une vraie base pourrait être perdue.
- **Heure figée :** tous les pointages de la démo auraient la même minute.

## Conséquences
- Le premier démarrage prend une quinzaine de secondes de plus.
- Changer la graine, les ordres ou une règle de l'application change la semaine ; les tests vérifient que chaque situation à montrer est toujours là.
- Les appels à l'agent pendant la démo restent réels, avec la clé et internet. La vidéo de secours reste à faire.
