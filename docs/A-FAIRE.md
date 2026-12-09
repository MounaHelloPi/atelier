# À faire

Ce qui n'a pas eu sa place dans la section « Pour moi » du compte rendu, et les écarts connus. Par priorité.

## Haute (repère du 20 décembre)
1. Fusionner les PR dans l'ordre indiqué par le dernier compte rendu.

## Obligatoire avant tout hébergement
2. **Authentification** de la propriétaire (décision du 5 décembre 2026 : pas avant la démo locale). Aujourd'hui, n'importe qui au poste agit comme la propriétaire (`docs/CHOIX.md` §5).
3. **Protection du journal sur PostgreSQL** avant de l'utiliser : les déclencheurs qui refusent modification et suppression n'existent que pour SQLite (`src/atelier/events.py`). Vérifier aussi les index uniques partiels du plan.

## Moyenne (avant la démo)
4. HTMX absent des gabarits alors que l'ADR 0014 le prévoit : le retirer de l'ADR (formulaires classiques, recommandé) ou l'ajouter.
5. Ajouter à `.env.example` (fichier fermé à Claude en lecture) : `ATELIER_TIMEZONE=Africa/Tunis`, `ATELIER_SHOP_URL=` (vide = boutique en mémoire ; `http://localhost:8081` pour le serveur factice) et `ATELIER_SHOP_API_KEY=` (`dev-key` pour le serveur factice, jamais la vraie clé).
6. Coupe : quantité coupée supérieure à la commande acceptée sans contrôle, règle à confirmer par la propriétaire.

## Basse (après la démo)
7. Vérificateur de types (mypy ou pyright) en CI : « typage complet » n'est vérifié par rien.
8. Verrouillage des dépendances (bornes basses seulement).
9. Retrait d'`apscheduler`, déclaré et inutilisé.
10. Coût par appel de l'agent : tokens relevés, coût non calculé.
