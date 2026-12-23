# À faire par la porteuse du projet

Seulement ce que Claude ne peut pas faire ou décider seul, et les écarts connus. L'ordre général est dans `docs/FEUILLE-DE-ROUTE.md`. L'ancienne liste, avec ses numéros (« point 4 », « point 9 »…), est dans `docs/archive/A-FAIRE-2026-12-22.md`.

## À faire
- [ ] **Relancer l'eval** (environ 0,32 $), sur la branche `claude/project-thread-0p2p8p` : `git pull`, puis `python -m tools.eval --nom lot-agent`. Verdict attendu : « accepté » sur les 31 cas. Ensuite, dire à Claude de fusionner les PR 118, 112 puis 113.
- [ ] **Faire essayer l'outil** à une ou deux personnes qui ne le connaissent pas, 10 minutes, sans les aider : « Préparer ma journée » sur une base vide, puis le pointage. Noter où elles hésitent.
- [ ] **Répéter la démo dans Docker**, connectée puis avec le plan B (`docs/demo.md`). Points à vérifier : `docs/FEUILLE-DE-ROUTE.md`.
- [ ] **Tourner la vidéo de secours** pendant une répétition réussie.
- [ ] **La veille de la démo :** vérifier le solde du crédit API. Un abonnement Claude ne fournit pas de crédit API.
- [ ] **Supprimer les branches déjà fusionnées** sur la page des branches de GitHub : Claude n'en a pas le droit. Garder celles des PR ouvertes.

## À décider
| Question | Recommandation |
|---|---|
| Imprévus en texte libre de l'écran Soucis : l'agent construit encore ce plan, contrairement à l'ADR 0038. Les confier au chat ? | Oui, après la PR 112 et avant la démo : un seul chemin, et le code construit tous les plans. |
| Audit des écrans, à corriger avant la démo : choisir taille et couleur dans une liste au lieu de taper un SKU ; ne plus dire « journée prête » quand il reste une étape ; remplacer les mots techniques ? | Oui pour les trois ; le reste de l'audit après la démo. |
| Horaires et jours de travail de l'atelier ? Sans eux, l'alerte de délai ne signale que les retards certains. | Les donner après la démo. |
| Temps de coupe : 2 minutes par pièce, valeur supposée ? | Garder pour la démo, mesurer ensuite. |
| Signaler chaque matin les lots restés en cours la veille ? | Après la démo. |

## Écarts connus, à corriger plus tard
- **Avant tout hébergement :** étape 6 bis ; protection du journal et index uniques du plan sur PostgreSQL (`src/atelier/events.py` ne protège que SQLite).
- Écran Soucis, liste « Ce qui est bloqué » : une carte s'affiche par son numéro et son opération, sans l'article ni le lot (fin du point 3 de la recette du 13 décembre).
- Une carte de retouche, ou un résultat de retouche, mal saisi ne se corrige pas à l'écran.
- « Typage complet » n'est vérifié par aucun outil en CI.
- Versions non figées : outils de développement et dépendances indirectes de la boutique factice.
- `WEBHOOK_SECRETS` reste dans `.env.example` et dans un test, alors que le webhook est abandonné (ADR 0018).
- L'eval réelle note neuf cas de plan construits par l'agent. Si les imprévus de Soucis passent au chat, ces cas ne servent plus qu'aux tests du code : les retirer de l'eval payante, et revoir l'ADR 0037 qui exige une eval réelle pour changer une règle.
