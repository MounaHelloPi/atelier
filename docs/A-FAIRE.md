# À faire

Les demandes qui n'ont pas eu leur place dans le compte rendu, et les écarts connus. Par priorité.

## Haute (repère du 20 décembre)
1. Fusionner les PR dans l'ordre indiqué par le dernier compte rendu.
2. ~~Essai du parcours simple~~ : fait le 12 décembre 2026, essai et validation délégués à Claude, aucun écart (`docs/planification.md`, 1.9).
3. **Pointage sur tablette pendant la démo ?** Aujourd'hui l'atelier n'est joignable que depuis le poste (ports liés à `127.0.0.1`, option A). Question pour la propriétaire : A, poste seul jusqu'à l'authentification (recommandé) ; B, réseau local assumé (réseau de confiance seulement, adresse du poste et règle de pare-feu Windows dans le guide).

3 bis. **Clé API avec du crédit** dans `.env` (guide `docs/installation.md` §1.3) : nécessaire pour l'eval réelle (tâche 3.1) et pour le chat. Un abonnement Claude ne fournit pas de crédit API.
3 ter. **Avis sur l'interface :** montrer le pointage (tâche 3.8) à une ou deux personnes qui ne connaissent pas l'outil, vers le 20 décembre, 10 minutes : comprennent-elles quoi faire sans explication ?

## Obligatoire avant tout hébergement
4. **Authentification** de la propriétaire (décision du 5 décembre 2026 : pas avant la démo locale). Aujourd'hui, n'importe qui au poste agit comme la propriétaire (`docs/CHOIX.md` §5).
5. **Protection du journal sur PostgreSQL** avant de l'utiliser : les déclencheurs qui refusent modification et suppression n'existent que pour SQLite (`src/atelier/events.py`). Vérifier aussi les index uniques partiels du plan.

## Moyenne (avant la démo)
6. HTMX absent des gabarits alors que l'ADR 0014 le prévoit : le retirer de l'ADR (formulaires classiques, recommandé) ou l'ajouter.
7. Ajouter à `.env.example` (fichier fermé à Claude en lecture) : `ATELIER_TIMEZONE=Africa/Tunis`, `ATELIER_SHOP_URL=` (vide = boutique en mémoire ; `http://localhost:8081` pour le serveur factice) et `ATELIER_SHOP_API_KEY=` (`dev-key` pour le serveur factice, jamais la vraie clé), `ATELIER_EXIT_REPLAN_MINUTES=30` (tâche 2.2).
8. Coupe : quantité coupée supérieure à la commande acceptée sans contrôle, règle à confirmer par la propriétaire.
8 bis. ~~Blocages (ADR 0026) : eval réelle~~ : cas « operation-bloquee » réussi 3 fois sur 3 le 12 décembre 2026 (`docs/eval/2026-12-12-retouche.md`).
8 ter. ~~Chat, imprévus et plan (tâche 3.5) : eval réelle~~ : acceptée le 12 décembre 2026, 41 essais sur 41 (`docs/eval/2026-12-12-chat-plan-2.md`).
8 sexies. **Pièces abîmées ou retouches saisies par erreur (tâches 4.1 et 4.2) :** aucune correction à l'écran (nombre de pièces, carte de retouche, résultat). Question à la propriétaire : ajouter « Annuler la dernière saisie » tant que la retouche n'a pas commencé (recommandé) ?
8 septies. ~~Retouche (tâche 4.2) : eval réelle~~ : acceptée le 12 décembre 2026, 44 essais sur 44 (`docs/eval/2026-12-12-retouche.md`).
8 quinquies. **Échéance passée :** refusée dans le chat (ADR 0025 : le code vérifie la date), encore acceptée par le formulaire. Question à la propriétaire : refuser aussi dans le formulaire (recommandé) ?
8 octies. **Plan manuel, rang laissé vide :** il est compté dans l'ordre des lignes, sans tenir compte des rangs repris du plan validé ; il peut tomber sur le rang d'une carte déjà là et le plan est refusé (« Deux cartes au même rang dans la file de … »). Vu le 13 décembre 2026 en préparant `docs/demo.md`, qui contourne en tapant les rangs. À corriger dans une tâche de code : placer un rang vide après la dernière carte de l'ouvrière (recommandé).
9. Secours de la démo prévu par l'ADR 0017 : mode simulé et données générées faits (tâche 4.4, ADR 0030). Essayé dans Docker le 12 décembre 2026. Déroulé de la démo, plans B et script de la vidéo : `docs/demo.md`. Reste, avant le 15 janvier : répéter avec l'agent et tourner la vidéo.

9 bis. **Démarche « Préparer ma journée » (tâche 3.10) :** la faire essayer par une personne qui ne connaît pas l'outil, sans l'aider, sur une base vide puis en mode démo. Noter où elle hésite.

## Basse (après la démo)
10. Vérificateur de types (mypy ou pyright) en CI : « typage complet » n'est vérifié par rien.
11. Verrouillage complet des dépendances : les versions d'exécution sont figées (`constraints.txt`), pas les outils de développement (pytest, ruff, faker) ni les dépendances indirectes de la boutique factice.
12. Coût par appel de l'agent : tokens relevés, coût non calculé.

## Décisions du 11 décembre 2026 (ADR 0024)
13. **Blocages au grand écran ?** Décidé par Claude pour l'instant : seulement sur l'écran de la propriétaire, car le grand écran ne montre ni motif ni retard. Question à la propriétaire avant la tâche 4.3 : confirmer, ou afficher aussi les causes au grand écran (recommandé : non).
14. **Libellé et commentaires à changer** : `src/atelier/locales/fr.json` ligne 207 (« Journée à compléter (exclue de l'évaluation) »), `src/atelier/planning/incidents.py` ligne 117 et `src/atelier/models.py` ligne 364 parlent d'une évaluation retirée. À changer dans une tâche de code, pas dans la PR de documentation.
