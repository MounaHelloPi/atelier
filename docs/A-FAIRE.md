# À faire

Les demandes qui n'ont pas eu leur place dans le compte rendu, et les écarts connus. Par priorité.

## À la maison (porteuse du projet, noté le 22 décembre 2026)
- [ ] Vérifier que le crédit API est bien rechargé.
- [ ] Lancer l'eval réelle de l'agent (31 cas) sur la branche `feat/e7-5-agent-propose` : `python -m tools.eval --nom lot-agent --comparer docs/eval/2026-12-13-effort-medium.json`.
- [ ] Si le verdict est « accepté », fusionner la PR 112, puis la PR 113 (la 113 contient la 112).
- [ ] Ensuite, répéter la démo connectée dans Docker, plan B compris (point 4).

## Haute (repère du 20 décembre)
1. ~~Fusionner les PR~~ : toutes les branches sont fusionnées dans `master` (vérifié le 21 décembre 2026).
2. ~~Essai du parcours simple~~ : fait le 12 décembre 2026, essai et validation délégués à Claude, aucun écart (`docs/planification.md`, 1.9).
3. ~~Pointage sur tablette pendant la démo ?~~ Décidé le 13 décembre 2026 : poste seul jusqu'à l'authentification (option A, déjà en place).

3 bis. **Clé API avec du crédit** dans `.env` (guide `docs/installation.md` §1.3) : nécessaire pour l'eval réelle (tâche 3.1) et pour le chat. Un abonnement Claude ne fournit pas de crédit API.
3 quater. **Avant le 15 janvier :** vérifier le solde du crédit API ; relancer Docker sur le code actuel (dernier essai le 12 décembre) ; vérifier que la consigne d'envoi du chat n'affirme plus « toutes partent » (point 8, PR 87) ; voir les cartes de la 3.6 avec le vrai agent dans le navigateur (jamais fait : crédit épuisé pendant la recette du 13 décembre).
3 quinquies. **Eval réelle du cache de prompt** (PR 99, fusionnée le 21 décembre 2026 sur la foi d'une eval simulée, crédit API épuisé) : quand le crédit revient, relancer `python -m tools.eval --nom 2026-12-21-cache --comparer docs/eval/2026-12-13-effort-medium.json` avec Sonnet (qualité et économie mesurée), puis la même eval avec Claude Haiku 5.5, effort moyen (`ATELIER_AGENT_MODEL=claude-haiku-5-5` ; l'effort est déjà `medium`, `AGENT_EFFORT`), pour confirmer la simulation (`docs/eval/2026-12-21-cache-simule.md`). Ajouter le tarif de Haiku au rapport (`tools/eval/report.py`) avant.
3 ter. **Avis sur l'interface :** montrer le pointage (tâche 3.8) à une ou deux personnes qui ne connaissent pas l'outil, vers le 20 décembre, 10 minutes : comprennent-elles quoi faire sans explication ?

## Obligatoire avant tout hébergement
4. **Authentification** de la propriétaire. Version allégée codée avant la démo (étape 6, ADR 0034 accepté) ; tâche 6.4 non terminée tant que la répétition connectée dans Docker et le plan B n'ont pas été rejoués. Reste avant tout hébergement : étape 6 bis (jeton CSRF, délai progressif, `debloquer`, expiration réglable, plusieurs comptes). **Avant le 15 janvier :** poser le mot de passe de démo (`docs/installation.md` §4 ter), répéter la démo connectée **dans Docker** de bout en bout, plan B `ATELIER_AUTH=desactivee` compris : le 21 décembre 2026, le démarrage Docker n'a pas pu être essayé par Claude (image `python:3.12-slim` inaccessible depuis son environnement) ; seuls `docker compose config` et le serveur lancé à la main ont été vérifiés.
5. **Protection du journal sur PostgreSQL** avant de l'utiliser : les déclencheurs qui refusent modification et suppression n'existent que pour SQLite (`src/atelier/events.py`). Vérifier aussi les index uniques partiels du plan.

## Moyenne (avant la démo)
6. ~~HTMX absent des gabarits~~ : ajouté avec l'ADR 0027 (tâche 3.7), servi depuis le dépôt.
7. ~~Compléter `.env.example`~~ : fait le 13 décembre 2026, toutes les variables lues par le code, avec leur valeur par défaut ; un test vérifie qu'il n'en manque aucune. `.env` reste fermé à Claude.
8. ~~Coupe : quantité coupée supérieure à la commande~~ : fait le 13 décembre 2026, à l'envoi la propriétaire choisit la commande seule ou tout (`docs/CHOIX.md` §26). Reste, avec la prochaine eval : la consigne du chat dit encore que « toutes partent à la boutique » (`src/atelier/chat/agent.py`) ; la carte, elle, montre le choix.
8 bis. ~~Blocages (ADR 0026) : eval réelle~~ : cas « operation-bloquee » réussi 3 fois sur 3 le 12 décembre 2026 (`docs/eval/2026-12-12-retouche.md`).
8 ter. ~~Chat, imprévus et plan (tâche 3.5) : eval réelle~~ : acceptée le 12 décembre 2026, 41 essais sur 41 (`docs/eval/2026-12-12-chat-plan-2.md`).
8 sexies. ~~Pièces abîmées saisies par erreur~~ : « Annuler la dernière saisie » sur l'écran de l'ordre depuis le 13 décembre 2026, tant que leur retouche n'est pas créée (`docs/CHOIX.md` §28). Reste sans correction à l'écran : une carte de retouche ou un résultat de retouche mal saisis.
8 septies. ~~Retouche (tâche 4.2) : eval réelle~~ : acceptée le 12 décembre 2026, 44 essais sur 44 (`docs/eval/2026-12-12-retouche.md`).
8 quinquies. ~~Échéance passée~~ : refusée aussi dans le formulaire depuis le 13 décembre 2026 (`docs/CHOIX.md` §27).
8 octies. ~~Plan manuel, rang laissé vide~~ : corrigé le 13 décembre 2026 (PR 70) ; une carte sans rang passe après la dernière carte de son ouvrière.
8 nonies. ~~Eval réelle de la 3.6 à finir~~ : finie le 13 décembre 2026 après la recharge, les deux cas 6 sur 6 (`docs/eval/2026-12-13-chat-c-fin.md`). Historique : crédit Anthropic épuisé le 13 décembre 2026 ; 58 essais sur 58 réussis (`docs/eval/2026-12-13-chat-c.md`), il manque `chat-coupe-sans-quantite` (1 essai) et `chat-envoi-rien-de-pret`. PR 72 à 75 fusionnées avant, à la demande de la porteuse du projet. Après recharge : `python -m tools.eval --cas chat-coupe-sans-quantite --cas chat-envoi-rien-de-pret` (environ 0,10 $).
9. Secours de la démo prévu par l'ADR 0017 : mode simulé et données générées faits (tâche 4.4, ADR 0030). Essayé dans Docker le 12 décembre 2026. Déroulé de la démo, plans B et script de la vidéo : `docs/demo.md`. Reste, avant le 15 janvier : répéter avec l'agent et tourner la vidéo.

9 bis. **Démarche « Préparer ma journée » (tâche 3.10) :** la faire essayer par une personne qui ne connaît pas l'outil, sans l'aider, sur une base vide puis en mode démo. Noter où elle hésite.

## Basse (après la démo)
10. Vérificateur de types (mypy ou pyright) en CI : « typage complet » n'est vérifié par rien.
11. Verrouillage complet des dépendances : les versions d'exécution sont figées (`constraints.txt`), pas les outils de développement (pytest, ruff, faker) ni les dépendances indirectes de la boutique factice.
12. ~~Coût par appel de l'agent~~ : tokens du cache relevés au journal et coût calculé par l'eval (PR 99, 21 décembre 2026).

## Décisions du 11 décembre 2026 (ADR 0024)
13. ~~Blocages au grand écran ?~~ Décidé le 13 décembre 2026 : sur l'écran de la propriétaire seulement (déjà en place).
14. ~~Libellé et commentaires sur une évaluation retirée~~ : corrigés le 13 décembre 2026.
