# Essai de bout en bout, avec un modèle SIMULÉ (21 décembre 2026)

**Rien ici ne vient du vrai modèle** : le crédit API était épuisé. Ce dossier montre la boucle de l'ADR 0036 et 0037 sur des données fictives ; il ne prouve pas la qualité de l'agent.

Ce qui est réel (le code de l'atelier) :
- Une base fictive : deux ouvrières, trois commandes, trois plans proposés par l'agent (faux client du code de tests), où la propriétaire donne chaque fois la finition à l'ouvrière de l'assemblage, avec deux motifs sur trois.
- `rapport.md` : calculé par `python -m tools.apprentissage --semaine 2026-W52`.
- `python -m tools.apprentissage proposer --semaine 2026-W52 --a-blanc` : les trois exemples envoyés auraient montré C01 et C02, aucun code ni prénom réel (vérifié).
- Les vérifications du code sur la réponse, puis l'écriture de `regles.txt`, `cas.yaml`, `proposition.md` et `trace.json`.
- `python -m tools.eval --a-blanc --cas-en-plus …/cas.yaml` : 29 cas valides, 61 essais prévus.

Ce qui est simulé :
- `reponse-simulee.json` : écrite par Claude à la place du modèle, après lecture de ce que `--a-blanc` aurait envoyé. Rejouée par `proposer --reponse` (la trace le dit : « réponse enregistrée »).
- L'eval n'a pas été lancée. Analyse à la main : aucun des 28 cas actuels n'a deux étapes d'un même lot, donc la nouvelle règle 3 ne change aucun attendu ; seul le numéro de la règle « la moins occupée » change (3 devient 4). À confirmer par l'eval réelle.
- Aucune adoption : `adopter` refuse une eval simulée (modèle différent de celui de l'application).

À refaire quand le crédit revient : `proposer` sans `--reponse` sur une vraie semaine, puis l'eval réelle et `adopter`.
