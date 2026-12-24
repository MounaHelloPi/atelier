# ADR 0037 : Les règles vivent dans un fichier du dépôt ; une règle proposée n'est adoptée qu'avec une eval réelle acceptée

- **Statut :** Accepté ; partiellement remplacé par l'ADR 0053 à sa fusion (commandes `proposer` et `adopter` ; le fichier de règles et ses versions restent)
- **Date :** 2026-12-21
- **Complète :** ADR 0036 (proposition de règle par l'agent), ADR 0024 (règles modifiées dans le dépôt, eval avant fusion)

## Contexte
Les règles de planification étaient une constante du code (`DEFAULT_RULES`), enregistrée en base comme version 1 au premier affichage du plan. Un changement de la constante n'arrivait jamais dans une base existante : rien ne reliait une PR fusionnée à la version utilisée par l'agent. L'ADR 0036 dit qu'une règle proposée est adoptée « dans la même PR » sans dire comment, ni comment l'eval l'autorise.

## Décision
- **Un fichier :** `src/atelier/planning/regles.txt` (livré avec le paquet et l'image). `DEFAULT_RULES` le lit.
- **Version suivante à la première utilisation :** si le texte du fichier diffère (aux espaces près) de la version active en base, l'ancienne est désactivée, la nouvelle devient version n+1, tracée au journal (`rules.activated`, `version`, `previous_version`). Les plans gardent leur `rules_version` : une décision reste rejouable avec les règles de son époque.
- **Rejeu sans appel :** `proposer --reponse fichier.json` passe une réponse enregistrée (une `trace.json`, ou une réponse simulée) dans les mêmes vérifications ; la trace dit « réponse enregistrée ».
- **Adoption :** `python -m tools.apprentissage adopter <dossier> --eval <rapport.json>` copie la règle dans `regles.txt` et le cas dans `tools/eval/cas/`, seulement si le rapport d'eval est « accepté », vient du modèle de l'application (une eval simulée est refusée), porte exactement ces règles et l'empreinte actuelle des consignes, et contient tous les cas, nouveau compris. Sinon rien n'est modifié. La règle n'est en service qu'à la fusion de la PR.

## Alternatives rejetées
- **Migration Alembic par changement de règles :** une migration par PR de règles, pour un texte.
- **Synchronisation au démarrage du serveur :** même effet, mais une écriture en base à chaque démarrage ; la première utilisation suffit et couvre aussi les scripts.
- **Adoption sans rapport d'eval :** contraire à « toute modification passe l'eval avant fusion ».

## Conséquences
- Modifier `regles.txt` à la main reste possible ; la règle de `CLAUDE.md` (eval avant fusion) s'applique comme avant.
- Le nombre de cas attendu dans `tests/test_eval.py` change à chaque adoption (la commande le rappelle).
