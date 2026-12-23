# Feuille de route

La seule liste de priorités du projet, à jour le 23 décembre 2026. Critères d'acceptation : `docs/planification.md`. Ce que la porteuse du projet doit faire ou décider elle-même : `docs/A-FAIRE.md`.

**Cap :** le 15 janvier 2027, montrer un outil de gestion qui planifie seul, en code, et un agent qui traduit une phrase en appels à ce même code (ADR 0038 et 0039).

## Avant la démo, dans l'ordre
| # | Travail | Qui | État |
|---|---|---|---|
| 1 | Eval réelle acceptée sur les 31 cas (tâche 7.5) | porteuse du projet | 30 sur 31 le 22 décembre ; correctif dans la PR 118, à relancer |
| 2 | Fusionner les PR 118, 112 puis 113 | Claude, après le verdict « accepté » | attend le n° 1 |
| 3 | Imprévus de l'écran Soucis : dernier plan encore construit par l'agent (ADR 0038) | décision, puis Claude | à décider, `docs/A-FAIRE.md` |
| 4 | Écrans : taille et couleur dans une liste, message « journée prête » juste, mots simples | décision, puis Claude | à décider, `docs/A-FAIRE.md` |
| 5 | Premier essai réel de l'auto-apprentissage (A.2, A.3) | porteuse du projet, avec Claude | jamais fait ; possible depuis le retour du crédit API |
| 6 | Démo : rejouer les étapes 7 à 9 de `docs/demo.md`, relever les tokens réels (tâche 7.6) | Claude | attend le n° 2 |
| 7 | Faire essayer « Préparer ma journée » et le pointage à une personne qui ne connaît pas l'outil (tâche 3.10) | porteuse du projet | en retard : prévu vers le 20 décembre |
| 8 | Répétition complète dans Docker, connectée, puis plan B (tâches 6.4 et 6.5) | porteuse du projet | jamais fait avec la connexion ; dernier essai Docker le 12 décembre |
| 9 | Vidéo de secours, pendant une répétition réussie | porteuse du projet | attend le n° 8 ; prévue du 11 au 14 janvier |

Si le temps manque, réduire d'abord les n° 4 et 5. Les n° 1, 2, 8 et 9 ne se sautent pas.

### À vérifier à la répétition (n° 8)
- Mot de passe de démo posé dans `.env`, sous forme de haché (`docs/installation.md` §4 ter).
- Session close après 15 minutes, vue dans un vrai navigateur.
- Pointage ouvert dans un autre profil du navigateur, sinon une ouvrière atteint les écrans de la propriétaire tant que sa session est ouverte (ADR 0040).
- Cartes du chat avec le vrai agent, dans le navigateur.
- `docs/demo.md`, étape 10 : après la PR 118, `--a-blanc` annonce 71 essais, pas 69.

## Après la démo, dans l'ordre
1. Étape 6 bis, sécurité : obligatoire avant tout hébergement.
2. Eval réelle avec Haiku 5.5, effort moyen, pour réduire le coût ; ajouter d'abord son tarif dans `tools/eval/report.py`.
3. Points restants de l'audit des écrans : menu de 11 entrées, numéro de carte à taper pour « autre lot », simulation en ligne sur téléphone.
4. Alerte de délai avec les vrais horaires, et temps de coupe réel.
5. PostgreSQL et hébergement, avec l'autorisation INPDP et l'avis juridique.
6. Étape 5 : pause sur consigne, première pièce bloquante.
7. Essai d'un modèle local, seulement si l'indépendance compte plus que le coût.
8. Le reste : « Après la démo » et « Idées » dans `docs/planification.md`.

## Décidé, à ne pas rouvrir sans raison nouvelle
- Le code construit le plan, l'agent n'est pas nécessaire (ADR 0038).
- Règle « même ouvrière pour tout le lot » : disponible, non activée (ADR 0041).
- Réutiliser tel quel un ancien plan validé : écarté, aucune situation ne s'est répétée sur 16 plans de démo.
- Page GitHub Pages : une simulation de planification sans connexion, ni documentation ni vitrine.
- Code d'ouvrière : lettres et chiffres, sans tiret.
- Boutique suspendue et SQLite jusqu'à la démo (ADR 0024).
