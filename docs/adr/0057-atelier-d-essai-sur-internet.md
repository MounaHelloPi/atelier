# ADR 0057 : L'atelier d'essai sur internet, avec Render et Neon

- **Statut :** Accepté
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0017 (rien en ligne avant la démo), ADR 0034 point 9 (toute l'étape 6 bis avant un hébergement), ADR 0051 (création du mot de passe sur le poste seulement)

## Contexte
La porteuse du projet veut essayer l'atelier sans être devant son poste (25 décembre 2026). Une seule utilisatrice, données fictives. La connexion allégée était prévue pour un poste, pas pour internet.

## Décision
- **Render** (offre gratuite, Francfort) lance l'image Docker du dépôt, **Neon** (offre gratuite) garde la base. `render.yaml` décrit tout, sans secret. Une version part en ligne quand `master` change et que la CI est verte.
- **La démo reste sur le poste.** C'est la même application (ADR 0052).
- **`ATELIER_HOSTED=oui`** ajoute des protections et n'en retire aucune :
  - premier mot de passe créé avec un code d'installation (`ATELIER_SETUP_CODE`, fabriqué par Render) ; sans code, personne ne peut le créer ;
  - cookie de session réservé à HTTPS (`Secure`), et HTTPS imposé au navigateur ;
  - pointage et grand écran réservés à la propriétaire connectée ;
  - après 10 connexions ratées en 15 minutes, plus aucun mot de passe n'est essayé ;
  - pages interdites dans le cadre d'un autre site et dans les moteurs de recherche.
- **Boutique fictive en mémoire**, jamais la vraie. Elle oublie tout à chaque réveil.
- **Dépense API :** une clé à part, avec un plafond mensuel et sans recharge automatique, réglés chez Anthropic. Un plafond dans le code ne protégerait pas d'une clé volée.

## Ce qui reste reporté
- **Jeton CSRF :** l'origine de chaque envoi est déjà contrôlée et le cookie est `SameSite=Strict`. Suffisant pour cet essai.
- Plusieurs comptes, sauvegarde automatique, autorisation INPDP et avis juridique : obligatoires avant toute donnée réelle.

## Risques acceptés
- Quelqu'un peut fermer la connexion en se trompant exprès dix fois tous les quarts d'heure. Une session déjà ouverte n'est pas coupée.
- L'offre gratuite s'endort après 15 minutes sans visite. Réveil mesuré avec la même puissance : 1 min 40.

## Alternatives rejetées
- **Base gratuite de Render :** effacée après 30 jours.
- **Tunnel vers le poste (Tailscale, Cloudflare) :** le poste doit rester allumé, Docker lancé.
- **Serveur loué :** payant, et mises à jour à faire soi-même.
- **Formule payante de Render (7 $ par mois) :** elle ne s'endort pas ; à prendre seulement si l'attente gêne.

## Conséquences
- Aucune migration, aucune dépendance.
- Les données de départ vieillissent aussi en ligne (ADR 0049).
