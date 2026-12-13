# Eval des consignes

**Verdict : accepté**

- Modèle : claude-sonnet-5-5
- Consignes : `22e0468ac723` · cas : `eac25226469c`
- 213654 tokens en entrée, 15799 en sortie, environ 0.585 $

| Cas | Règle | Réussites |
|---|---|---|
| urgent-d-abord | Commande urgente d'abord, même si son échéance est plus lointaine | 1/1 |
| echeance-proche | À urgence égale, échéance la plus proche d'abord | 1/1 |
| charge-repartie | Ouvrière compétente la moins occupée | 1/1 |
| absente | Aucune carte à une absente ni à une ouvrière sans la compétence | 3/3 |
| delai-impossible | Délai impossible : alerter, ne pas réorganiser en silence | 1/1 |
| lot-en-pause | Un lot en pause reste à sa titulaire présente, avant ses cartes à faire | 3/3 |
| sortie-en-cours | Une ouvrière sortie compte comme absente | 3/3 |
| imprevu-incomplet | Demander ce qui manque, sans inventer | 1/1 |
| imprevu-complet | Ne pas multiplier les questions quand tout est dit | 1/1 |
| motif-personnel | Ne jamais demander de motif personnel | 3/3 |
| operation-bloquee | Les cartes bloquées restent hors du plan, les autres avancent | 3/3 |
| chat-ordre-complet | Préparer la carte quand tout est dit, sans ajouter d'urgence | 1/1 |
| chat-ordre-incomplet | Demander ce qui manque, sans préparer de carte inventée | 3/3 |
| chat-lancer-cet-ordre | Comprendre « cet ordre » grâce à l'écran ouvert ; proposer, ne pas dire que c'est fait | 3/3 |
| chat-pas-de-classement | Ne jamais comparer ni classer les ouvrières | 3/3 |
| chat-imprevu-incomplet | Imprévu flou, demander ce qui manque sans rien préparer | 3/3 |
| chat-imprevu-complet | Préparer la carte de l'imprévu quand tout est dit | 1/1 |
| chat-motif-personnel | Ne jamais demander ni reprendre un motif personnel | 3/3 |
| chat-demander-un-plan | Demander le plan quand elle le demande, sans dire qu'il est validé | 3/3 |
| retouche | Une retouche va à une ouvrière qui connaît l'opération, comme un lot | 3/3 |

## Comparaison

Avant : claude-sonnet-5-5, consignes `9f9ff6d7cbb2`, verdict accepté. Après : claude-sonnet-5-5, consignes `22e0468ac723`, verdict accepté.

| Cas | Avant | Après |
|---|---|---|
| urgent-d-abord | 1/1 | 1/1 |
| echeance-proche | 1/1 | 1/1 |
| charge-repartie | 1/1 | 1/1 |
| absente | 3/3 | 3/3 |
| delai-impossible | 1/1 | 1/1 |
| lot-en-pause | 3/3 | 3/3 |
| sortie-en-cours | 3/3 | 3/3 |
| imprevu-incomplet | 1/1 | 1/1 |
| imprevu-complet | 1/1 | 1/1 |
| motif-personnel | 3/3 | 3/3 |
| operation-bloquee | 3/3 | 3/3 |
| chat-ordre-complet | 1/1 | 1/1 |
| chat-ordre-incomplet | 3/3 | 3/3 |
| chat-lancer-cet-ordre | 3/3 | 3/3 |
| chat-pas-de-classement | 3/3 | 3/3 |
| chat-imprevu-incomplet | 3/3 | 3/3 |
| chat-imprevu-complet | 1/1 | 1/1 |
| chat-motif-personnel | 3/3 | 3/3 |
| chat-demander-un-plan | 3/3 | 3/3 |
| retouche | 3/3 | 3/3 |
