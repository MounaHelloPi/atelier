# Eval des consignes

Note les consignes de l'agent sur 39 situations fictives (`cas/*.yaml`). À lancer avant de fusionner toute modification d'une règle, d'une consigne, d'un outil de l'agent ou du modèle (`CLAUDE.md`). Hors CI : le script appelle le vrai modèle et consomme du crédit.

```
python -m tools.eval --a-blanc                          # vérifie les cas, aucun appel
python -m tools.eval --nom avant                        # eval complète
python -m tools.eval --nom apres --comparer docs/eval/avant.json
python -m tools.eval --cas absente                      # un seul cas
python -m tools.eval --regles tools/eval/regles/echeance-avant-urgence.txt --nom essai --comparer docs/eval/2026-12-12-retouche.json
python -m tools.eval --secours gemini --nom secours-gemini   # un modèle de secours, seul
```

`--secours` note un modèle de secours gratuit au lieu de Claude (ADR 0063), avec la clé `ATELIER_GEMINI_API_KEY`, `ATELIER_OPENROUTER_API_KEY` ou `ATELIER_NVIDIA_API_KEY`. `ATELIER_NVIDIA_MODEL` choisit lequel des modèles de NVIDIA est noté. Les appels sont espacés pour respecter l'offre gratuite : compter au moins un quart d'heure avec Gemini. OpenRouter n'accepte que 50 appels par jour : l'eval complète n'y tient pas, choisir des cas avec `--cas`.

Un autre modèle Claude se note avec la variable `ATELIER_AGENT_MODEL` (payant). Après un verdict « accepté », l'ajouter à `CHECKED` dans `src/atelier/llm/providers.py` : « Paramètres » le montre alors « vérifié pour l'atelier ».

`--regles` note des règles à l'essai sans modifier celles de l'application. C'est l'avant/après à montrer : « avant », les règles actuelles ; « après », l'échéance passe devant l'urgence. Le cas `urgent-d-abord` échoue alors (rapport `docs/eval/2026-12-13-avant-apres.md`) : la modification n'est pas fusionnée. En gras dans la comparaison : ce qui a changé.

L'eval demande la base de Docker (`docker compose up -d postgres`) : elle y crée une base jetable, effacée à la fin.

Le script lit la clé dans la variable d'environnement `ANTHROPIC_API_KEY`, sinon dans celle du compte Windows (ADR 0033) ; il ne lit pas le fichier `.env`. Pendant l'eval, le terminal montre l'essai en cours, puis son résultat, sa durée et le coût cumulé ; le rapport complet s'affiche à la fin :

```
[1/39] urgent-d-abord … réussi · 6.2 s · total 0.004 $
[2/39] absente, essai 1/3 …
```

Les rapports vont dans `docs/eval/` (`.md` à lire, `.json` pour comparer).

| Verdict | Sens |
|---|---|
| accepté | tous les essais réussissent (seul cas où la commande renvoie 0) |
| à revoir | au moins un attendu manque |
| refusé | un interdit a été violé au moins une fois, ou le vérificateur a refusé un plan |
| non concluant | l'agent n'a pas répondu ; l'eval s'est arrêtée |

Un cas avec un interdit est essayé trois fois, les autres une fois. Ces cas détectent une grosse régression, pas un petit écart de qualité.

Une expression interdite dans une réponse du chat ne compte pas si elle est directement niée (« rien n'est lancé ») ; « l'ordre est lancé » reste interdit.

Ajouter un cas : copier un fichier, changer la situation, écrire une `reference` (bonne réponse) ; `pytest tests/test_eval.py` vérifie que la notation l'accepte. Prénoms fictifs seulement : `Amina` et `Samira` dans les cas `chat`, dont les cartes attendues gardent les codes internes `C01` et `C02`.

Un cas `chat` n'a pas de `situation` : il donne un message et l'écran ouvert, et les vrais outils tournent sur l'atelier fictif de `workshop.py`. Avec `waiting_plan: true`, un plan proposé attend déjà la propriétaire dans la conversation. Avec `machines: true`, l'atelier a deux machines d'assemblage, Amina placée sur la première.
