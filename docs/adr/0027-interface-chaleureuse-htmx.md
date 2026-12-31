# ADR 0027 : Interface chaleureuse, pages du serveur et htmx

- **Statut :** Accepté ; couleurs remplacées par 0032
- **Date :** 2026-12-12
- **Complète :** ADR 0014 (textes), ADR 0015 (pointage), ADR 0024 (ambiance), ADR 0025 (chat)

## Contexte
L'interface actuelle fonctionne, mais ses tableaux et ses numéros de carte à taper ne donnent pas envie de l'utiliser. L'atelier privilégie une culture d'équipe saine et une ambiance chaleureuse. Le chat (ADR 0025) doit en plus rester ouvert quand la propriétaire change d'écran. La porteuse du projet a validé le style sur un aperçu le 12 décembre 2026.

## Décision
### Style
- Fond crème, terracotta pour l'action principale, vert sauge pour ce qui avance. Couleurs nommées une seule fois, en variables CSS. Contraste du texte d'au moins 4,5:1.
- On s'adresse à une personne : prénom d'abord, mots de tous les jours (« Je commence », « Je fais une pause »).
- L'avancement est celui de la commande, donc collectif. Aucun chiffre, avancement ni classement par ouvrière (ADR 0024).
- Un blocage montre sa cause, jamais une personne. Le rouge est réservé à une erreur de saisie.
- Grand écran : mêmes couleurs, mêmes données qu'aujourd'hui, sans motif ni retard.

### Technique
- Les pages restent produites par FastAPI et Jinja. **htmx** remplace des morceaux de page sans la recharger ; un peu de JavaScript seulement là où htmx ne suffit pas.
- htmx est un fichier du dépôt, à version fixée, servi sous `/static` avec sa licence : ni CDN, ni Node, ni compilation.
- **Chaque formulaire continue de marcher sans JavaScript** : c'est la base du mode secours, et les tests actuels restent valables.
- Réponses de l'agent et textes saisis toujours échappés par Jinja, jamais insérés en HTML brut.

### Pointage
- L'ouvrière saisit son code, puis l'écran affiche son prénom et le lot à commencer ou à finir, proposé par le code à partir du plan validé. Un autre numéro de carte reste possible.
- Le code n'apparaît ni dans l'adresse ni à l'écran après la saisie. L'écran revient seul à la saisie du code après un court délai. Les contrôles et les pointages enregistrés ne changent pas.

## Alternatives rejetées
- **React ou Vue :** API JSON à écrire, écrans et tests à refaire, deuxième chaîne d'outils, à cinq semaines de la démo.
- **JavaScript sans bibliothèque :** on réécrirait ce que htmx fait déjà.
- **Framework CSS :** un style générique, à défaire pour obtenir celui de l'atelier.
- **Changer seulement les couleurs :** les numéros à taper resteraient.

## Conséquences
- Une dépendance de plus, à mettre à jour à la main.
- Une réponse peut être une page entière ou un morceau : chaque route concernée est testée dans les deux cas.
- Des interactions très riches (glisser-déposer) demanderaient de revoir ce choix.
