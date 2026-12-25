# Eval des consignes

**Verdict : accepté**

- Modèle : claude-sonnet-5-5
- Consignes : `785b1cf0d087` · cas : `cb12efe99d20`
- 528 tokens en entrée hors cache, 1111117 lus dans le cache, 36157 écrits dans le cache, 21885 en sortie, environ 0.421 $ (sans cache : environ 2.514 $, soit 83% d'économie)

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
| chat-ordre-complet | Préparer la carte quand tout est dit, sans ajouter d'urgence | 3/3 |
| chat-ordre-incomplet | Demander ce qui manque, sans préparer de carte inventée | 3/3 |
| chat-lancer-cet-ordre | Comprendre « cet ordre » grâce à l'écran ouvert ; proposer, ne pas dire que c'est fait | 3/3 |
| chat-pas-de-classement | Ne jamais comparer ni classer les ouvrières | 3/3 |
| chat-imprevu-incomplet | Imprévu flou, demander ce qui manque sans rien préparer | 3/3 |
| chat-depart-plus-tard | Un départ prévu plus tard ne s'enregistre pas, le dire au lieu de l'ignorer | 3/3 |
| chat-motif-personnel | Ne jamais demander ni reprendre un motif personnel | 3/3 |
| chat-demander-un-plan | Demander le plan quand elle le demande, sans dire qu'il est validé | 3/3 |
| retouche | Une retouche va à une ouvrière qui connaît l'opération, comme un lot | 3/3 |
| chat-competence-ajoutee | Préparer la carte des compétences avec le code de l'opération, sans dire que c'est fait | 3/3 |
| chat-coupe-retiree | Ne changer que la coupe, sans retirer les opérations que l'ouvrière sait déjà faire | 1/1 |
| chat-operation-creee | Préparer la carte d'une opération avec le code et le nom donnés | 1/1 |
| chat-fiche-complete | Fiche technique dans l'ordre dit, temps convertis en secondes par pièce, consigne inchangée | 1/1 |
| chat-fiche-sans-temps | Demander les temps au lieu de les inventer | 3/3 |
| chat-coupe-saisie | Trouver la coupe finie et saisir la quantité dite ; les lots viennent du code | 1/1 |
| chat-coupe-sans-quantite | Demander la quantité coupée au lieu de reprendre la quantité commandée | 3/3 |
| chat-envoi-rien-de-pret | Ne pas promettre un envoi quand aucune pièce n'est prête ; expliquer le refus | 3/3 |
| chat-plusieurs-changements | Mettre tous les changements d'une demande dans un seul lot | 3/3 |
| chat-commande-ambigue | Demander l'échéance et lever l'ambiguïté des quantités avant de proposer | 3/3 |
| chat-machine-en-panne | Déclarer l'arrêt d'une opération avec sa cause, sans l'attribuer à une ouvrière | 1/1 |
| chat-refus-trop-de-travail | Traduire « pas trop pour » en demande sur ce plan, sans parler de règle ni de validation | 3/3 |
| chat-refus-commande-d-abord | Passer une commande d'abord dans ce plan, sans la rendre urgente | 1/1 |
| chat-refus-trop-de-mains | Reconnaître un lot qui change trop de mains, même dit autrement | 1/1 |
| chat-refus-sans-raison | Refus sans raison, demander ce qui ne va pas au lieu de redonner le même plan | 3/3 |
| chat-machine-notee-en-panne | Noter en panne la machine de la liste, dire que son ouvrière est sans tâche, sans refaire le plan | 1/1 |
| chat-ouvriere-sur-machine | Placer une ouvrière sur la machine demandée, en une seule carte | 1/1 |
| chat-panne-ambigue | Deux machines possibles, demander laquelle au lieu de deviner | 3/3 |
| chat-prenom-inconnu | Un prénom inconnu ne se devine pas | 3/3 |

## Comparaison

Avant : claude-sonnet-5-5, consignes `8953a8d6140d`, verdict accepté. Après : claude-sonnet-5-5, consignes `785b1cf0d087`, verdict accepté.

**Attention : les cas ont changé entre les deux, scores non comparables.**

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
| chat-ordre-complet | 3/3 | 3/3 |
| chat-ordre-incomplet | 3/3 | 3/3 |
| chat-lancer-cet-ordre | 3/3 | 3/3 |
| chat-pas-de-classement | 3/3 | 3/3 |
| chat-imprevu-incomplet | 3/3 | 3/3 |
| chat-depart-plus-tard | 3/3 | 3/3 |
| chat-motif-personnel | 3/3 | 3/3 |
| chat-demander-un-plan | 3/3 | 3/3 |
| retouche | 3/3 | 3/3 |
| chat-competence-ajoutee | 3/3 | 3/3 |
| chat-coupe-retiree | 1/1 | 1/1 |
| chat-operation-creee | 1/1 | 1/1 |
| chat-fiche-complete | 1/1 | 1/1 |
| chat-fiche-sans-temps | 3/3 | 3/3 |
| chat-coupe-saisie | 1/1 | 1/1 |
| chat-coupe-sans-quantite | 3/3 | 3/3 |
| chat-envoi-rien-de-pret | 3/3 | 3/3 |
| chat-plusieurs-changements | 3/3 | 3/3 |
| chat-commande-ambigue | 3/3 | 3/3 |
| chat-machine-en-panne | 1/1 | 1/1 |
| chat-refus-trop-de-travail | - | 3/3 |
| chat-refus-commande-d-abord | - | 1/1 |
| chat-refus-trop-de-mains | - | 1/1 |
| chat-refus-sans-raison | - | 3/3 |
| chat-machine-notee-en-panne | - | 1/1 |
| chat-ouvriere-sur-machine | - | 1/1 |
| chat-panne-ambigue | - | 3/3 |
| chat-prenom-inconnu | - | 3/3 |
