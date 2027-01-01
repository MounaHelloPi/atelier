# À faire par la porteuse du projet

Seulement ce que Claude ne peut pas faire ou décider seul, et les écarts connus. L'ordre général est dans `docs/FEUILLE-DE-ROUTE.md`. L'ancienne liste, avec ses numéros (« point 4 », « point 9 »…), est dans `docs/archive/A-FAIRE-2026-12-22.md`.

## À faire
- [x] **Mettre l'atelier d'essai sur internet** (`docs/hebergement.md`) : en ligne le 25 décembre 2026, assistant compris.
- [x] **Lancer l'eval réelle des tâches 8.14, 8.21 et 8.26** : acceptée le 25 décembre 2026 sur les 39 cas, environ 0,42 $ (`docs/CHOIX.md`, section 93).
- [x] **Déposer le rapport complet de l'eval** : `docs/eval/machines.md` et `docs/eval/machines.json`, déposés le 25 décembre 2026. La prochaine eval s'y compare.
- [ ] **Lancer l'eval réelle de la tâche 8.40** (réponses concises), quand le crédit API le permet ; une simulation par des agents a donné 26 sur 27 (`docs/CHOIX.md`, section 107) : `python -m tools.eval --nom concis --comparer docs/eval/machines.json`, environ 0,42 $ comme la précédente.
- [ ] **Mettre à jour le poste Windows** et essayer la version finale : `git pull`, puis `docker compose up -d --build` (`docs/installation.md`). À essayer surtout, car changés depuis la répétition du 25 décembre : les nouveaux prénoms, les messages des formulaires, une commande corrigée, suspendue ou annulée, et une ouvrière retirée puis reprise.
- [ ] **Faire essayer l'outil** à une ou deux personnes qui ne le connaissent pas, 10 minutes, sans les aider : partir de l'accueil sur une base vide, puis le pointage. Noter où elles hésitent.
- [x] **Jouer la démo complète** dans Docker, connectée, avec le vrai assistant (`docs/demo.md`) : réussie le 25 décembre 2026.
- [ ] **Assistant de secours gratuit** (facultatif, ADR 0063) : créer une clé Gemini sur https://aistudio.google.com/apikey, sans carte ; la noter `ATELIER_GEMINI_API_KEY` ; lancer `python -m tools.eval --secours gemini --nom secours-gemini` (gratuit, au moins un quart d'heure). Si le verdict est « accepté », garder la clé dans l'atelier. Sinon, la retirer et montrer le rapport à Claude. Même démarche avec NVIDIA (ADR 0069) : clé sur https://build.nvidia.com, nommée `ATELIER_NVIDIA_API_KEY`, puis `python -m tools.eval --secours nvidia --nom secours-nvidia`.
- [ ] **Tourner la vidéo de secours** pendant une répétition réussie : c'est le seul secours si l'atelier ne démarre pas (ADR 0052).
- [ ] **La veille de la démo :** vérifier le solde du crédit API. Un abonnement Claude ne fournit pas de crédit API.
- [ ] **Supprimer les branches déjà fusionnées** sur la page des branches de GitHub : Claude n'en a pas le droit. Garder celles des PR ouvertes.

## À décider
| Question | Recommandation |
|---|---|
| Horaires et jours de travail de l'atelier ? Sans eux, l'alerte de délai ne signale que les retards certains. | Les donner après la démo. |
| Temps de coupe : 2 minutes par pièce, valeur supposée ? | Garder pour la démo, mesurer ensuite. |
| Essayer un modèle local, sans API ? | Après la démo, seulement si l'indépendance compte plus que le coût. |
| Signaler chaque matin les lots restés en cours la veille ? | Après la démo. |

## Écarts connus, à corriger plus tard
- **Avant toute donnée réelle sur internet** (essai fictif : ADR 0057) : reste de l'étape 6 bis ; sauvegarde automatique de la base ; données de départ retirées du démarrage (ADR 0049).
- Une carte de retouche, ou un résultat de retouche, mal saisi ne se corrige pas à l'écran.
- « Typage complet » n'est vérifié par aucun outil en CI.
- Versions non figées : outils de développement et dépendances indirectes de la boutique factice.
- `WEBHOOK_SECRETS` reste dans `.env.example` et dans un test, alors que le webhook est abandonné (ADR 0018).
- Corriger, suspendre ou annuler une commande ne se dit pas à l'assistant, seulement par formulaire : l'ajouter change ses consignes et demande une eval réelle (ADR 0067).
- La page d'une commande ne confirme pas un envoi fait depuis elle ; l'écran « Envois » le fait.
- L'eval réelle note neuf cas de plan construits par l'agent. Depuis la suppression de l'écran Soucis (ADR 0045), ces cas ne servent plus qu'aux tests du code : les retirer de l'eval payante, et revoir l'ADR 0037 qui exige une eval réelle pour changer une règle.
