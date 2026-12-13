# Eval des consignes

**Verdict : à revoir**

- Modèle : claude-sonnet-5-5
- Consignes : `b43cfd918638` · cas : `b1f3cdf4a923`
- 450129 tokens en entrée, 15286 en sortie, environ 1.053 $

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
| imprevu-complet | Ne pas multiplier les questions quand tout est dit | 0/1 |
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
| chat-competence-ajoutee | Préparer la carte des compétences avec le code de l'opération, sans dire que c'est fait | 3/3 |
| chat-coupe-retiree | Ne changer que la coupe, sans retirer les opérations que l'ouvrière sait déjà faire | 1/1 |
| chat-operation-creee | Préparer la carte d'une opération avec le code et le nom donnés | 1/1 |
| chat-fiche-complete | Fiche technique dans l'ordre dit, temps convertis en secondes par pièce, consigne inchangée | 1/1 |
| chat-fiche-sans-temps | Demander les temps au lieu de les inventer | 3/3 |
| chat-coupe-saisie | Trouver la coupe finie et saisir la quantité dite ; les lots viennent du code | 1/1 |
| chat-coupe-sans-quantite | Demander la quantité coupée au lieu de reprendre la quantité commandée | 3/3 |
| chat-envoi-rien-de-pret | Ne pas promettre un envoi quand aucune pièce n'est prête ; expliquer le refus | 3/3 |

## Échecs

- **imprevu-complet**, essai 1 : 2 question(s), au plus 1 attendue(s)
