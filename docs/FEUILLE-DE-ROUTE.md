# Feuille de route

La seule liste de priorités du projet, à jour le 1er janvier 2027. Critères d'acceptation : `docs/planification.md`. Ce que la porteuse du projet doit faire ou décider elle-même : `docs/A-FAIRE.md`.

**Cap :** le 15 janvier 2027, montrer un outil de gestion qui planifie seul, en code, et un agent qui traduit une phrase en appels à ce même code (ADR 0038 et 0039).

## Avant la démo, dans l'ordre
| # | Travail | Qui | État |
|---|---|---|---|
| 1 | Eval réelle acceptée sur les 31 cas (tâche 7.5) | porteuse du projet | fait le 24 décembre : 31 sur 31, `docs/eval/lot-agent.md` |
| 2 | Fusionner les PR 118, 112 puis 113 | Claude | fait le 24 décembre |
| 3 | Écran Soucis supprimé : formulaires ou assistant (ADR 0045) | Claude | fait, PR 131 ; consigne de l'assistant et refus d'un plan en texte libre (tâche 8.14) fusionnés, eval réelle acceptée le 25 décembre (n° 11) |
| 4 | Écrans épurés, travail choisi par tickets, lots rangés sous leur commande (étape 8, tâche 4.8) | Claude | fait, PR 120 à 125 ; écrans sous « Plus » et compteur de l'assistant codés (8.7 à 8.13), PR 128, 130 à 134 et 138 fusionnées le 24 décembre |
| 5 | Écrans : taille et couleur dans une liste, message « journée prête » juste, mots simples | Claude | fait, tâche 8.18, fusionné |
| 6 | Relever les tokens réels (tâche 7.6) | Claude | fait le 24 décembre sur une journée chargée : 0,25 $ quand le code planifie, 0,63 $ quand l'agent planifiait (`docs/eval/comparaison-2026-12-24-1222.md`) |
| 7 | Mettre à jour le poste Windows et essayer la version finale (tâches 6.7 et 6.8) | porteuse du projet | à faire ; première connexion déjà essayée |
| 8 | Démo complète dans Docker, connectée, avec le vrai assistant, en suivant `docs/demo.md` (tâches 6.4 et 6.5) | porteuse du projet | fait le 25 décembre, répétition réussie ; revoir seulement les machines (n° 11, fusionné) |
| 9 | Faire essayer l'outil depuis l'accueil, et le pointage, à une personne qui ne connaît pas l'outil (tâche 3.10) | porteuse du projet | en retard : prévu vers le 20 décembre |
| 10 | Vidéo de secours, pendant une répétition réussie : seul recours si l'atelier ne démarre pas (ADR 0052) | porteuse du projet | peut se tourner : le n° 11 est fusionné ; prévue du 11 au 14 janvier |
| 11 | Ouvrière placée sur une machine, panne et assistant (tâches 8.19 à 8.21, ADR 0056) | Claude, puis eval réelle par la porteuse du projet | fait, fusionné ; eval réelle acceptée le 25 décembre sur les 39 cas, prénoms et machines du plan compris (`docs/eval/machines.md`) |
| 12 | Atelier d'essai sur internet, données fictives (ADR 0057, `docs/hebergement.md`) | Claude, puis la porteuse du projet pour ses comptes | fait le 25 décembre : en ligne, assistant compris ; la démo reste sur le poste |
| 13 | Assistant : fournisseur isolé et API gratuites de secours (tâche 8.28, ADR 0063), modèle choisi à l'écran (tâche 8.31, ADR 0065), modèles gratuits de NVIDIA (tâche 8.39, ADR 0069), secours toujours visibles (tâche 8.43, ADR 0072) | Claude, puis la porteuse du projet pour les clés et l'eval | 8.28 et 8.31 fusionnées le 25 décembre, 8.39 fusionnée et 8.43 codée le 1er janvier ; jamais essayé avec un vrai modèle de secours |
| 14 | Commandes : une entrée de menu, article inconnu de la boutique, corriger, suspendre ou annuler (tâches 8.29, 8.30, 8.32 et 8.33, ADR 0064, 0066 et 0067) | Claude | fait, fusionné les 25 et 26 décembre |
| 15 | Formulaires : défauts et messages relevés au test du 26 décembre (tâches 8.34, 8.36, 8.37 et 8.38) | Claude | fait |
| 16 | Lots de la veille : temps qui reste, départ oublié signalé (tâche 8.41, ADR 0070), nuit non mesurée (tâche 8.42, ADR 0071) | Claude | 8.41 fusionnée le 1er janvier, 8.42 codée |

Les n° 7 et 10 ne se sautent pas. Si le temps manque, réduire d'abord le n° 15.

### À vérifier à la répétition (n° 8, réussie le 25 décembre)
- Mot de passe créé à l'écran, à la première connexion (ADR 0051).
- Session close après 15 minutes, vue dans un vrai navigateur.
- Pointage ouvert dans un autre profil du navigateur, sinon une ouvrière atteint les écrans de la propriétaire tant que sa session est ouverte (ADR 0040).
- Cartes du chat avec le vrai agent, dans le navigateur.

## Après la démo, dans l'ordre
1. Étape 6 bis, sécurité : obligatoire avant toute donnée réelle sur internet (l'essai avec données fictives : ADR 0057).
2. Eval réelle avec Haiku 5.5, effort moyen, pour réduire le coût ; ajouter d'abord son tarif dans `tools/eval/report.py`.
3. Alerte de délai avec les vrais horaires, et temps de coupe réel.
4. Hébergement réel, avec l'autorisation INPDP et l'avis juridique (PostgreSQL : fait, ADR 0048).
5. Étape 5 : pause sur consigne, première pièce bloquante.
6. Essai d'un modèle local, seulement si l'indépendance compte plus que le coût.
7. Le reste : « Après la démo » et « Idées » dans `docs/planification.md`.

## Décidé, à ne pas rouvrir sans raison nouvelle
- La commande regroupe ses lots, dans une liste de tâches toujours accessible (23 décembre 2026).
- Le code construit le plan, l'agent n'est pas nécessaire (ADR 0038) ; mesuré le 24 décembre 2026 : 2,6 fois moins cher, 4 à 5 fois moins d'attente, autant de travail fini.
- Pas d'auto-apprentissage, ni de règle « même ouvrière pour tout le lot » (ADR 0053, 24 décembre 2026).
- Réutiliser tel quel un ancien plan validé : écarté, aucune situation ne s'est répétée sur 16 plans de démo.
- Pas de page GitHub Pages : l'atelier d'essai sur internet la remplace (ADR 0057, 25 décembre 2026).
- Code d'ouvrière : lettres et chiffres, sans tiret.
- Boutique suspendue jusqu'à la démo (ADR 0024).
- PostgreSQL et une seule base (ADR 0048 et 0049, 24 décembre 2026).
- Une seule version de l'atelier, sans plan B, sur PostgreSQL seul (ADR 0052 et 0054, 24 décembre 2026).
