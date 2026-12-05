# À faire par la porteuse du projet

Demandes qui n'ont pas eu leur place dans la section « Pour moi » du compte rendu. Par priorité.

## Haute (bloque le repère du 20 décembre)
1. Fusionner dans l'ordre : #15 (`fix/e1-4-depart-pause`), #10 (`feat/e1-5-coupe-lots`), #11 (`feat/e1-6-plan`), puis la PR `docs/compte-rendu-choix`.

## Moyenne (avant la démo)
2. Authentification de la propriétaire : la garder absente pour la démo locale (recommandé) ou ajouter un code propriétaire ? Voir `docs/CHOIX.md` §5.
3. HTMX : le retirer de l'ADR 0014 (formulaires classiques, recommandé) ou l'ajouter ? Voir `docs/CHOIX.md` §6.
4. Fuseau de l'atelier et mélange heure locale / UTC (`docs/CHOIX.md` §3).

## Basse (après la démo)
5. Vérificateur de types en CI, verrouillage des dépendances, retrait d'`apscheduler`.
6. Déclencheurs du journal sous PostgreSQL ; coût par appel de l'agent ; version datée du modèle.
