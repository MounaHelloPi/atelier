# À faire

Ce qui n'a pas eu sa place dans la section « Pour moi » du compte rendu, et les écarts connus. Par priorité.

## Haute (repère du 20 décembre)
1. Fusionner les PR dans l'ordre indiqué par le dernier compte rendu.
2. Essai du parcours simple par la propriétaire selon le scénario `docs/essai-1-9.md` (critère de la tâche 1.9), avant le 20 décembre : environ 60 minutes, Docker Desktop installé.
3. **Pointage sur tablette pendant la démo ?** Aujourd'hui l'atelier n'est joignable que depuis le poste (ports liés à `127.0.0.1`, option A). Question pour la propriétaire : A, poste seul jusqu'à l'authentification (recommandé) ; B, réseau local assumé (réseau de confiance seulement, adresse du poste et règle de pare-feu Windows dans le guide).

## Obligatoire avant tout hébergement
4. **Authentification** de la propriétaire (décision du 5 décembre 2026 : pas avant la démo locale). Aujourd'hui, n'importe qui au poste agit comme la propriétaire (`docs/CHOIX.md` §5).
5. **Protection du journal sur PostgreSQL** avant de l'utiliser : les déclencheurs qui refusent modification et suppression n'existent que pour SQLite (`src/atelier/events.py`). Vérifier aussi les index uniques partiels du plan.

## Moyenne (avant la démo)
6. HTMX absent des gabarits alors que l'ADR 0014 le prévoit : le retirer de l'ADR (formulaires classiques, recommandé) ou l'ajouter.
7. Ajouter à `.env.example` (fichier fermé à Claude en lecture) : `ATELIER_TIMEZONE=Africa/Tunis`, `ATELIER_SHOP_URL=` (vide = boutique en mémoire ; `http://localhost:8081` pour le serveur factice) et `ATELIER_SHOP_API_KEY=` (`dev-key` pour le serveur factice, jamais la vraie clé).
8. Coupe : quantité coupée supérieure à la commande acceptée sans contrôle, règle à confirmer par la propriétaire.
9. Secours de la démo prévu par l'ADR 0017 (mode simulé, données générées, vidéo) : absent. Le mode simulé est la tâche 4.4 ; la vidéo reste à faire avant le 15 janvier.
10. Affichage tablette (vérifié le 12 décembre 2026 avec Edge sans fenêtre, 768 × 1024 et 1024 × 768 ; aucun débordement horizontal) : en paysage, la deuxième rangée de boutons du pointage (« Début de lot », « Fin de lot ») passe sous le bas de l'écran, et le clavier tactile en cachera davantage ; sur le grand écran, le SKU se coupe au trait d'union et le numéro de carte n'est pas mis en avant pour une lecture de loin. Correction de feuille de style, à faire avant l'essai si la propriétaire pointe sur tablette.

## Basse (après la démo)
11. Vérificateur de types (mypy ou pyright) en CI : « typage complet » n'est vérifié par rien.
12. Verrouillage complet des dépendances : les versions d'exécution sont figées (`constraints.txt`), pas les outils de développement (pytest, ruff, faker) ni les dépendances indirectes de la boutique factice.
13. Retrait d'`apscheduler`, déclaré et inutilisé.
14. Coût par appel de l'agent : tokens relevés, coût non calculé.
