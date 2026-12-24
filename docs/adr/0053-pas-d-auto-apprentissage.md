# ADR 0053 : Pas d'auto-apprentissage, les règles se changent à la main

- **Statut :** Proposé
- **Date :** 2026-12-24
- **Remplace :** ADR 0035 (rapport des écarts, motif d'un changement), ADR 0036 (règle proposée par l'agent), ADR 0041 (règles proposées par critères)
- **Remplace en partie :** ADR 0037 (la commande `adopter` ; le fichier de règles et ses versions restent)
- **Complète :** ADR 0038 (plan construit par le code), ADR 0050 (refuser un plan)

## Contexte
Une boucle d'apprentissage avait été construite en trois temps : comparer chaque semaine le plan proposé au plan validé, demander à l'agent d'en tirer une règle, puis l'adopter par une PR. Elle n'a tourné que sur des corrections et une réponse simulées, jamais avec le vrai modèle. La porteuse du projet la juge inutile (24 décembre 2026) :
- une seule utilisatrice et peu de plans : trop peu d'écarts pour en tirer une règle ;
- le code construit le plan (ADR 0038) : il y a peu d'appels au modèle, donc peu à économiser ;
- une règle nouvelle demande du code de toute façon, et la propriétaire peut dire elle-même ce qui ne lui convient pas (ADR 0050).

## Décision
- **Retirés :** le rapport hebdomadaire des écarts ; `tools.apprentissage` (`proposer`, `adopter`, `demonstration`) et son essai simulé ; l'option `--cas-en-plus` de l'eval ; le champ facultatif « Dire pourquoi » quand la propriétaire donne un travail à une autre ouvrière, qui n'alimentait que ce rapport ; la règle facultative « même ouvrière pour tout le lot » de `regles.txt`, jamais activée.
- **Gardés, parce qu'ils servent à autre chose :**
  - `regles.txt` et sa lecture stricte : le planificateur en tire la priorité des cartes ;
  - la table des versions de règles : chaque décision porte la version suivie, ce qui la rend rejouable ;
  - le journal des plans (proposé, changé, validé, refusé) : c'est la trace d'audit ;
  - la demande « un lot change trop de mains » en refusant un plan (ADR 0050). Elle garde le lot à la même ouvrière pour ce plan seulement ; le calcul ne vient plus d'une règle ;
  - l'eval des consignes, `--regles` compris.
- **Aucune migration :** l'apprentissage n'avait pas de table, il lisait le journal. Les motifs déjà notés y restent, car le journal ne se modifie pas (ADR 0016) ; plus rien ne les lit.
- **Changer une règle :** une PR sur `regles.txt`, passée à l'eval comme avant.

## Alternatives rejetées
- **Garder le code sans s'en servir :** du code, des tests et des documents à tenir à jour pour rien.
- **Garder seulement le rapport hebdomadaire :** personne ne le lit, et le journal permet de le refaire.
- **Supprimer la table des versions de règles :** une ancienne décision ne dirait plus quelles règles elle suivait.

## Conséquences
- L'atelier n'apprend plus que les durées réelles : médiane après 5 lots, calculée par le code.
- La règle « même ouvrière pour tout le lot » demanderait du code si la propriétaire voulait l'activer pour tous les plans. Remplace la décision du 22 décembre 2026 qui la gardait disponible.
