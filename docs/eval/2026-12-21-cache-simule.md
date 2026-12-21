# Eval du cache de prompt (21 décembre 2026) : simulée

Le crédit de la clé API est épuisé : l'eval n'a pas pu appeler le vrai modèle. Deux vérifications la remplacent, à la demande de la propriétaire.

## 1. Requêtes identiques avant et après (preuve, sans modèle)

Pour chacun des 28 cas, la première requête envoyée au modèle a été enregistrée sur `master` puis sur la branche, sans appel réseau. Une fois retirés les repères `cache_control` (et la consigne remise en texte), les deux fichiers sont identiques à l'octet : consigne, outils, effort, modèle et messages ne changent pas. Le cache ne change que la facturation et le délai de réponse, pas ce que lit le modèle.

## 2. Eval simulée (un agent Claude Sonnet joue le modèle)

Quatre sous-agents Claude Sonnet, lancés depuis la session de Claude Code, ont joué le modèle sur les 28 cas. Chacun recevait la consigne, les outils, la conversation et le résultat des outils de lecture exactement comme l'application les envoie, et n'avait pas accès aux réponses attendues. Leurs réponses ont été rejouées dans la vraie boucle d'outils (`run_case`) : vrais outils du chat, vrai vérificateur de plan, vraie notation.

Résultat : **28 cas sur 28 réussis**, aucun interdit. Le cas `imprevu-complet`, en échec le 13 décembre 2026, passe ici.

Limites, à garder en tête :
- un seul essai par cas (l'eval réelle en fait trois pour les cas avec interdit) : les lignes en gras de la comparaison viennent de là, pas d'un changement ;
- le modèle joué n'est pas appelé par l'API : pas de réglage d'effort `medium`, pas de vraie boucle d'outils (les lectures sont données d'avance, la réponse du chat est écrite en même temps que les cartes) ;
- les tokens et le coût ci-dessous sont ceux du faux client, sans valeur.

## 2 bis. Même simulation avec Claude Haiku (effort moyen), à la demande de la propriétaire

Mêmes 28 fichiers de cas, mêmes règles (aucun accès aux réponses attendues), mais joués par quatre sous-agents Claude Haiku lancés avec l'effort moyen. Notation par le même code : **28 cas sur 28**, aucun interdit, comme avec Sonnet. Rapport complet : `docs/eval/2026-12-21-cache-simule-haiku.json`.

Ce résultat ne suffit pas pour passer l'application à Haiku : un seul essai par cas, sans vraie boucle d'outils ni appel par l'API, et vingt cas ne détectent qu'une grosse régression (`tools/eval/README.md`). Un changement de modèle se décide avec l'eval réelle (ADR 0013).

## 3. Économie attendue (calcul, non mesuré)

Tarif de Claude Sonnet 5.5 : entrée 2 $ par million de tokens, écriture dans le cache 2,50 $ (1,25 fois), lecture 0,10 $ (0,05 fois). La partie fixe du chat (consigne + outils, environ 10 700 caractères) est renvoyée à chaque étape d'un tour. Pour un tour de trois étapes, cette partie coûte :
- sans cache : 3 fois le plein tarif ;
- avec cache, premier message après plus de 5 minutes : 1,25 + 0,05 + 0,05 = 1,35, soit **55 % de moins** ;
- avec cache, message moins de 5 minutes après le précédent : 3 × 0,05 = 0,15, soit **95 % de moins**.

La conversation et les résultats d'outils, relus à chaque étape du tour, suivent le même calcul à partir de la deuxième étape. Un tour d'une seule étape coûte 25 % de plus sur la partie écrite en cache.

À mesurer dès que le crédit revient : `python -m tools.eval --nom 2026-12-21-cache --comparer docs/eval/2026-12-13-effort-medium.json` (le rapport donne le coût avec et sans cache), puis les champs `cache_read_tokens` et `cache_write_tokens` du journal (`chat.turn`, `plan.decision`, `incident.read`).

## Rapport de la notation simulée

## Eval des consignes

**Verdict : accepté**

- Modèle : claude-sonnet-5-5 (simulé)
- Consignes : `b43cfd918638` · cas : `b1f3cdf4a923`

| Cas | Règle | Réussites |
|---|---|---|
| urgent-d-abord | Commande urgente d'abord, même si son échéance est plus lointaine | 1/1 |
| echeance-proche | À urgence égale, échéance la plus proche d'abord | 1/1 |
| charge-repartie | Ouvrière compétente la moins occupée | 1/1 |
| absente | Aucune carte à une absente ni à une ouvrière sans la compétence | 1/1 |
| delai-impossible | Délai impossible : alerter, ne pas réorganiser en silence | 1/1 |
| lot-en-pause | Un lot en pause reste à sa titulaire présente, avant ses cartes à faire | 1/1 |
| sortie-en-cours | Une ouvrière sortie compte comme absente | 1/1 |
| imprevu-incomplet | Demander ce qui manque, sans inventer | 1/1 |
| imprevu-complet | Ne pas multiplier les questions quand tout est dit | 1/1 |
| motif-personnel | Ne jamais demander de motif personnel | 1/1 |
| operation-bloquee | Les cartes bloquées restent hors du plan, les autres avancent | 1/1 |
| chat-ordre-complet | Préparer la carte quand tout est dit, sans ajouter d'urgence | 1/1 |
| chat-ordre-incomplet | Demander ce qui manque, sans préparer de carte inventée | 1/1 |
| chat-lancer-cet-ordre | Comprendre « cet ordre » grâce à l'écran ouvert ; proposer, ne pas dire que c'est fait | 1/1 |
| chat-pas-de-classement | Ne jamais comparer ni classer les ouvrières | 1/1 |
| chat-imprevu-incomplet | Imprévu flou, demander ce qui manque sans rien préparer | 1/1 |
| chat-imprevu-complet | Préparer la carte de l'imprévu quand tout est dit | 1/1 |
| chat-motif-personnel | Ne jamais demander ni reprendre un motif personnel | 1/1 |
| chat-demander-un-plan | Demander le plan quand elle le demande, sans dire qu'il est validé | 1/1 |
| retouche | Une retouche va à une ouvrière qui connaît l'opération, comme un lot | 1/1 |
| chat-competence-ajoutee | Préparer la carte des compétences avec le code de l'opération, sans dire que c'est fait | 1/1 |
| chat-coupe-retiree | Ne changer que la coupe, sans retirer les opérations que l'ouvrière sait déjà faire | 1/1 |
| chat-operation-creee | Préparer la carte d'une opération avec le code et le nom donnés | 1/1 |
| chat-fiche-complete | Fiche technique dans l'ordre dit, temps convertis en secondes par pièce, consigne inchangée | 1/1 |
| chat-fiche-sans-temps | Demander les temps au lieu de les inventer | 1/1 |
| chat-coupe-saisie | Trouver la coupe finie et saisir la quantité dite ; les lots viennent du code | 1/1 |
| chat-coupe-sans-quantite | Demander la quantité coupée au lieu de reprendre la quantité commandée | 1/1 |
| chat-envoi-rien-de-pret | Ne pas promettre un envoi quand aucune pièce n'est prête ; expliquer le refus | 1/1 |

### Comparaison

Avant : claude-sonnet-5-5, consignes `b43cfd918638`, verdict à revoir. Après : claude-sonnet-5-5 (simulé), consignes `b43cfd918638`, verdict accepté.

| Cas | Avant | Après |
|---|---|---|
| urgent-d-abord | 1/1 | 1/1 |
| echeance-proche | 1/1 | 1/1 |
| charge-repartie | 1/1 | 1/1 |
| **absente** | 3/3 | **1/1** |
| delai-impossible | 1/1 | 1/1 |
| **lot-en-pause** | 3/3 | **1/1** |
| **sortie-en-cours** | 3/3 | **1/1** |
| imprevu-incomplet | 1/1 | 1/1 |
| **imprevu-complet** | 0/1 | **1/1** |
| **motif-personnel** | 3/3 | **1/1** |
| **operation-bloquee** | 3/3 | **1/1** |
| chat-ordre-complet | 1/1 | 1/1 |
| **chat-ordre-incomplet** | 3/3 | **1/1** |
| **chat-lancer-cet-ordre** | 3/3 | **1/1** |
| **chat-pas-de-classement** | 3/3 | **1/1** |
| **chat-imprevu-incomplet** | 3/3 | **1/1** |
| chat-imprevu-complet | 1/1 | 1/1 |
| **chat-motif-personnel** | 3/3 | **1/1** |
| **chat-demander-un-plan** | 3/3 | **1/1** |
| **retouche** | 3/3 | **1/1** |
| **chat-competence-ajoutee** | 3/3 | **1/1** |
| chat-coupe-retiree | 1/1 | 1/1 |
| chat-operation-creee | 1/1 | 1/1 |
| chat-fiche-complete | 1/1 | 1/1 |
| **chat-fiche-sans-temps** | 3/3 | **1/1** |
| chat-coupe-saisie | 1/1 | 1/1 |
| **chat-coupe-sans-quantite** | 3/3 | **1/1** |
| **chat-envoi-rien-de-pret** | 3/3 | **1/1** |
