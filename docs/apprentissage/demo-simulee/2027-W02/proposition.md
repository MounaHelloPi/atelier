# Proposition de règle (2027-W02)

Proposée par l'agent à partir des écarts de la semaine (ADR 0036). **Rien n'est en service** : la règle n'entre dans l'application qu'après l'eval et la fusion de la PR par la porteuse du projet.

Réponse : SIMULÉ (reponse-demo.json).

## Explication de l'agent

Cette semaine, la propriétaire a rendu plusieurs fois l'étape suivante d'un lot à l'ouvrière qui avait fait l'étape précédente ; ses motifs le disent. Le critère same_worker suit cette habitude, sauf si l'échéance est menacée.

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
+3. L'étape suivante d'un lot à la même ouvrière, si elle est présente et compétente.
+4. Sinon, ouvrière compétente la moins occupée.
+5. Si l'échéance est menacée, la plus rapide.
+6. Si les délais sont impossibles, alerter, ne pas réorganiser en silence.
```

## Effet calculé par le code sur la semaine

- Changements de la propriétaire que le planificateur retrouve seul : 0 sur 2 avec les règles actuelles, 2 sur 2 avec les règles proposées.
- Tous les cas de plan existants passent encore ; le nouveau échoue avec les règles actuelles et passe avec les règles proposées.

## Cas d'eval `lot-a-la-meme-ouvriere`

L'étape suivante d'un lot reste à la même ouvrière, si elle est présente et compétente

## Avant de fusionner

```
python -m tools.eval --regles docs/apprentissage/demo-simulee/2027-W02/regles.txt --cas-en-plus docs/apprentissage/demo-simulee/2027-W02/cas.yaml --nom 2027-W02-regle --comparer <dernier rapport .json>
```

- Verdict « accepté » exigé, nouveau cas compris.
- Puis, dans la même PR : `python -m tools.apprentissage adopter docs/apprentissage/demo-simulee/2027-W02 --eval docs/eval/<rapport>.json` copie la règle dans `src/atelier/planning/regles.txt` et le cas dans `tools/eval/cas/` (refusé sans eval réelle acceptée, nouveau cas compris).
- En service seulement à la fusion par la porteuse du projet.
