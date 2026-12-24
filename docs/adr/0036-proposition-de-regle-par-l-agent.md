# ADR 0036 : L'agent propose une règle et un cas d'eval, la PR et l'eval décident

- **Statut :** Remplacé par l'ADR 0053 à sa fusion ; avant : Accepté (21 décembre 2026, PR 104 fusionnée)
- **Date :** 2026-12-21
- **Complète :** ADR 0035 (rapport des écarts, point 3), ADR 0013 (un seul agent), ADR 0024 (règles modifiées dans le dépôt, eval avant fusion)

## Contexte
Le rapport hebdomadaire (ADR 0035) dit ce que la propriétaire change dans les plans de l'agent, regroupé par type et par opération. Décision de la porteuse du projet (21 décembre 2026) : étape suivante, l'agent propose une règle et un cas d'eval tirés de ces écarts, validés par PR. Le crédit API est épuisé : tout doit être testable sans appel réel.

## Décision
- **Commande locale, hors de l'application :** `python -m tools.apprentissage proposer --semaine 2026-W51`. Rien dans les écrans, rien dans l'image Docker. Elle lit la base sans rien y écrire.
- **Même agent, même modèle** (ADR 0013) : la boucle d'outils de l'application, un seul outil de sortie (`submit_rule_proposal`), deux étapes au plus, effort et cache identiques.
- **Ce que reçoit l'agent :** les règles actives, le rapport Markdown (sans ouvrière) et au plus trois exemples par type de changement, choisis par le code (avec motif d'abord). Un exemple contient la photo de l'atelier, le plan proposé et le plan changé. **Les codes sont remplacés par C01, C02… et renumérotés à chaque exemple**, textes libres compris : rien ne relie deux exemples à une même personne, aucun profil ne peut se former.
- **Pas d'appel inutile :** moins de 3 changements dans la semaine (`--min-ecarts`), aucun appel. `--a-blanc` affiche ce qui serait envoyé, sans appel.
- **L'agent peut ne rien proposer** (`rule_found=false`, avec la raison).
- **Vérifications du code, avant toute écriture :** règles différentes des règles actives ; aucun code ni prénom réel dans les règles et l'explication ; aucun code d'exemple (C01…) dans les règles ; cas valide au format de `tools/eval/cas`, de sorte « plan », identifiant nouveau, qui vérifie quelque chose, sans code ni prénom réel ; la bonne réponse du cas passe le vérificateur et la notation.
- **Fichiers :** `docs/apprentissage/<semaine>/` reçoit toujours `rapport.md` et `trace.json` (entrée, sortie, tokens, refus : décision tracée et rejouable) ; et, si tout passe, `regles.txt`, `cas.yaml`, `proposition.md` (explication, différence des règles, commande d'eval).
- **Eval :** `python -m tools.eval --regles …/regles.txt --cas-en-plus …/cas.yaml`. Nouvelle option `--cas-en-plus` : ajoute un cas hors de `tools/eval/cas` pour cette eval seulement.
- **Adoption :** une PR par proposition. Verdict « accepté » exigé, nouveau cas compris. Si la porteuse du projet valide, la même PR change les règles et déplace le cas dans `tools/eval/cas/`. Aucune règle ne change autrement.

## Alternatives rejetées
- **Journal brut ou vrais codes envoyés à l'agent :** l'agent pourrait apprendre « A1 prend la finition », un profil individuel (ADR 0024).
- **Proposition automatique chaque semaine, ou PR ouverte par la commande :** une dépense et une action externe sans décision de la porteuse du projet ; la commande se lance à la main.
- **Second agent spécialisé :** contraire à l'ADR 0013.
- **Cas écrit dans `tools/eval/cas/` directement :** il entrerait dans l'eval de tout le monde avant d'être validé.

## Conséquences
- Un appel au modèle par proposition (quelques milliers de tokens), seulement à la demande.
- La qualité dépend du nombre d'écarts : en démo, peu de plans de l'agent.
- Le cas inventé par l'agent est relu dans la PR comme un cas écrit à la main.
