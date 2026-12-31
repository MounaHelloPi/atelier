# ADR 0025 : Chat avec l'agent comme accueil, formulaires en mode secours

- **Statut :** Accepté ; partiellement remplacé par 0038
- **Date :** 2026-12-12
- **Complète :** ADR 0013, ADR 0014, ADR 0022

## Contexte
L'idée d'origine du projet est un agent qui traduit le texte libre de la propriétaire. Aujourd'hui, seuls les imprévus se décrivent en texte libre ; ordres, fiches et coupe passent par des formulaires. La propriétaire a décidé le 12 décembre 2026 de tout gérer par le chat et de réserver les formulaires aux pannes de l'agent.

## Décision
- **Un seul chat, sur tous les écrans de la propriétaire.** La conversation est unique : elle s'affiche dans un panneau commun et continue quand la propriétaire change d'écran ; sur l'accueil, elle occupe toute la page. Elle est gardée en base, pas dans le navigateur. L'écran ouvert est indiqué à l'agent (« lance cet ordre »). Ni le pointage ni le grand écran n'affichent le chat : les ouvrières les utilisent.
- **Agent :** c'est toujours le seul agent (ADR 0013) ; il choisit les fonctions du backend à appeler, le code fait les calculs et les contrôles.
- **Deux sortes d'outils.** Lecture : exécutée tout de suite, sans prénom dans la réponse. Proposition : elle ne change aucune donnée de l'atelier, elle prépare une **carte de confirmation**.
- **Confirmation :** le code vérifie la proposition (référence, quantités, date), puis la revérifie quand la propriétaire confirme. L'enregistrement réutilise les fonctions des formulaires (`create_order`, `launch_order`…). Une carte ne s'exécute qu'une fois. Ce qui manque est demandé, jamais inventé.
- **Mode secours :** pas de connexion, clé absente ou refusée, crédit épuisé, service saturé ou autre erreur : le message de la propriétaire est gardé, un bandeau donne la cause, les formulaires s'affichent. Le retour se fait par « Réessayer l'agent ».
- **Hors du chat :** pointage (ADR 0015), correction des heures (interdite à l'agent, ADR 0023), création d'une ouvrière (prénom). Un message qui contient un prénom connu est refusé avant l'envoi (ADR 0022).
- **Trace :** messages, appels d'outils, cartes et décisions vont dans le journal, en ajout seul.
- **Clé :** l'application utilise une clé API avec du crédit. Un abonnement Claude ne fournit pas de crédit API.
- **Livraison par morceaux :** ordre, suivi et mode secours (3.4), imprévus et plan (3.5), puis le reste s'il reste du temps (3.6). Un formulaire reste affiché tant que sa saisie n'est pas dans le chat.

## Alternatives rejetées
- **Un chat par écran ou par ordre :** la propriétaire devrait savoir où écrire, et l'agent perdrait le fil.
- **Texte libre qui préremplit chaque formulaire :** la propriétaire devrait encore choisir le bon écran.
- **L'agent enregistre directement :** contraire à « il propose, la propriétaire décide ».
- **Supprimer les formulaires :** plus rien ne marcherait sans connexion.
- **Interroger l'API en arrière-plan pour revenir seul au chat :** chaque essai est facturé.

## Conséquences
- Le parcours normal dépend d'une connexion et d'un crédit : la démo garde une vidéo de secours (ADR 0017).
- Le coût par message augmente avec la longueur de la conversation : longueur envoyée au modèle à borner.
- Un prénom inconnu de la base n'est pas détecté (limite de l'ADR 0022, plus exposée avec un chat) : rappel à l'écran.
- La consigne du chat est nouvelle : elle passe l'eval (tâche 3.1) avant fusion.
