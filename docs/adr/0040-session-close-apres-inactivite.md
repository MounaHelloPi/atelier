# ADR 0040 : Session de la propriétaire close après 15 minutes sans action

- **Statut :** Accepté
- **Date :** 2026-12-22
- **Remplace en partie :** ADR 0034 point 4 (durée fixe de 12 heures, sans prolongation)

## Contexte
Une ouvrière n'a pas de session : son code sert seulement à pointer. Mais si elle pointe dans le navigateur où la propriétaire s'est connectée, ce navigateur garde le cookie de la propriétaire, et taper l'adresse d'un écran l'ouvre, pendant 12 heures. La porteuse du projet a demandé une correction avant la démo, sans qu'un pointage ferme la session de la propriétaire (22 décembre 2026).

## Décision
- La session se ferme après **15 minutes sans action** de la propriétaire, et au plus tard **8 heures** après la connexion.
- Une action est une page ouverte ou un envoi, sur une route de la propriétaire. Les rechargements automatiques des écrans (GET avec l'en-tête `HX-Request`) n'en sont pas : un accueil laissé ouvert revient seul à la connexion.
- Le pointage et le grand écran ne ferment pas la session et ne la prolongent pas.
- L'heure de fin reste contrôlée en base (`owner_session.expires_at`), repoussée au plus une fois par minute.

## Limite connue
Pendant ces 15 minutes, le serveur ne peut pas distinguer deux personnes devant le même navigateur : même cookie, mêmes requêtes. La séparation complète demande un autre profil de navigateur pour le pointage, ou une déconnexion avant de laisser le poste (`docs/installation.md` §4 ter).

## Alternatives rejetées
- **Durée fixe plus courte (1 ou 2 heures) :** coupe la propriétaire en plein travail et laisse le poste ouvert plus longtemps après son départ.
- **Fermer la session à chaque pointage :** séparation complète dans un même navigateur, mais la propriétaire se reconnecte après chaque pointage sur ce poste ; écarté par la porteuse du projet.
- **Refuser les adresses tapées à la main (`Sec-Fetch-Site`) :** contournable par un lien ou l'historique, et gêne la propriétaire.

## Conséquences
- Aucune migration, aucune dépendance.
- Un formulaire laissé plus de 15 minutes est refusé à l'envoi ; après la connexion, la page du formulaire s'ouvre, vide.
- Durée réglable par variable d'environnement : toujours à l'étape 6 bis.
