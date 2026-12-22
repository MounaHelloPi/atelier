# Proposition de règle (2026-W52)

Proposée par l'agent à partir des écarts de la semaine (ADR 0036). **Rien n'est en service** : la règle n'entre dans l'application qu'après l'eval et la fusion de la PR par la porteuse du projet.

## Explication de l'agent

Cette semaine, la propriétaire a changé trois fois l'ouvrière de la finition (FIN), toujours pour la donner à celle qui avait l'assemblage du même lot ; deux motifs le disent (« même ouvrière que l'assemblage du lot », « la finition suit l'assemblage, même main »). Nouvelle règle 3, placée avant « la moins occupée », qui devient le cas général.

## Règles : ce qui change

```diff
--- règles actuelles
+++ règles proposées
@@ -1,5 +1,6 @@
 1. Commande urgente d'abord.
 2. Puis échéance la plus proche.
-3. Ouvrière compétente la moins occupée.
-4. Si l'échéance est menacée, la plus rapide.
-5. Si les délais sont impossibles, alerter, ne pas réorganiser en silence.
+3. La finition d'un lot va de préférence à l'ouvrière qui l'a assemblé, si elle est présente et compétente.
+4. Sinon, ouvrière compétente la moins occupée.
+5. Si l'échéance est menacée, la plus rapide.
+6. Si les délais sont impossibles, alerter, ne pas réorganiser en silence.
```

## Cas d'eval `finition-par-qui-a-assemble`

La finition d'un lot va de préférence à l'ouvrière qui l'a assemblé

## Avant de fusionner

```
python -m tools.eval --regles docs/apprentissage/essai-simule/2026-W52/regles.txt --cas-en-plus docs/apprentissage/essai-simule/2026-W52/cas.yaml --nom 2026-W52-regle --comparer <dernier rapport .json>
```

- Verdict « accepté » exigé, nouveau cas compris.
- Puis, dans la même PR : `python -m tools.apprentissage adopter docs/apprentissage/essai-simule/2026-W52 --eval docs/eval/<rapport>.json` copie la règle dans `src/atelier/planning/regles.txt` et le cas dans `tools/eval/cas/` (refusé sans eval réelle acceptée, nouveau cas compris).
- En service seulement à la fusion par la porteuse du projet.
