# À faire par la porteuse du projet

Seulement ce que Claude ne peut pas faire ou décider seul, et les écarts connus. L'ordre général est dans `docs/FEUILLE-DE-ROUTE.md`. L'ancienne liste, avec ses numéros (« point 4 », « point 9 »…), est dans `docs/archive/A-FAIRE-2026-12-22.md`.

## À faire
- [ ] **Lancer l'eval réelle de la tâche 8.14**, sur la branche de sa PR, avant de la fusionner (environ 0,40 $) : `docker compose up -d postgres`, un seul cas d'abord (`python -m tools.eval --cas chat-refus-trop-de-travail --nom essai`), puis tout (`python -m tools.eval --nom refus-libre --comparer docs/eval/lot-agent.json`).
- [ ] **Mettre à jour le poste Windows** et essayer la version finale : `git pull`, puis `docker compose up -d --build` (`docs/installation.md`).
- [ ] **Faire essayer l'outil** à une ou deux personnes qui ne le connaissent pas, 10 minutes, sans les aider : « Préparer ma journée » sur une base vide, puis le pointage. Noter où elles hésitent.
- [ ] **Jouer la démo complète** dans Docker, connectée, avec le vrai assistant (`docs/demo.md`). Points à vérifier : `docs/FEUILLE-DE-ROUTE.md`.
- [ ] **Tourner la vidéo de secours** pendant une répétition réussie : c'est le seul secours si l'atelier ne démarre pas (ADR 0052).
- [ ] **La veille de la démo :** vérifier le solde du crédit API. Un abonnement Claude ne fournit pas de crédit API.
- [ ] **Supprimer les branches déjà fusionnées** sur la page des branches de GitHub : Claude n'en a pas le droit. Garder celles des PR ouvertes.

## À décider
| Question | Recommandation |
|---|---|
| Audit des écrans, à corriger avant la démo : choisir taille et couleur dans une liste au lieu de taper un SKU ; ne plus dire « journée prête » quand il reste une étape ; remplacer les mots techniques ? | Oui pour les trois ; le reste de l'audit après la démo. |
| Horaires et jours de travail de l'atelier ? Sans eux, l'alerte de délai ne signale que les retards certains. | Les donner après la démo. |
| Temps de coupe : 2 minutes par pièce, valeur supposée ? | Garder pour la démo, mesurer ensuite. |
| Essayer un modèle local, sans API ? | Après la démo, seulement si l'indépendance compte plus que le coût. |
| Signaler chaque matin les lots restés en cours la veille ? | Après la démo. |

## Écarts connus, à corriger plus tard
- **Avant tout hébergement :** étape 6 bis ; sauvegarde automatique de la base ; données de départ retirées du démarrage (ADR 0049).
- Une carte de retouche, ou un résultat de retouche, mal saisi ne se corrige pas à l'écran.
- « Typage complet » n'est vérifié par aucun outil en CI.
- Versions non figées : outils de développement et dépendances indirectes de la boutique factice.
- `WEBHOOK_SECRETS` reste dans `.env.example` et dans un test, alors que le webhook est abandonné (ADR 0018).
- L'eval réelle note neuf cas de plan construits par l'agent. Depuis la suppression de l'écran Soucis (ADR 0045), ces cas ne servent plus qu'aux tests du code : les retirer de l'eval payante, et revoir l'ADR 0037 qui exige une eval réelle pour changer une règle.
