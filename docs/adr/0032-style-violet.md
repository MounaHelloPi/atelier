# ADR 0032 : Style clair et violet

- **Statut :** Proposé
- **Date :** 2026-12-12
- **Remplace en partie :** ADR 0027 (seulement les couleurs crème, terracotta et vert sauge)

## Contexte
À l'usage, la porteuse du projet ne trouve pas les couleurs attirantes. Elle a fourni le 12 décembre 2026 une image de référence : couleurs, composants, police et tailles.

## Décision
- Fond gris très clair, cartes blanches à ombre douce, violet pour l'action, vert pour ce qui est fait. Boutons en pilule ; étapes de la journée en pastilles reliées.
- Police Roboto si le poste l'a, sinon celle du système. Texte de 16 px, titres de 24, 20 et 16 px, texte secondaire de 14 px.
- Pointage et grand écran gardent des caractères plus grands : ils se lisent debout ou de loin.
- Le violet de l'image est un peu foncé là où il porte du texte : contraste d'au moins 4,5:1, vérifié par les tests.
- L'adresse de la feuille de style change avec le fichier : le navigateur ne montre pas l'ancien style après une mise à jour.

Le reste de l'ADR 0027 ne change pas : mots de tous les jours, aucun chiffre par ouvrière, rouge réservé aux erreurs, htmx, formulaires sans JavaScript.

## Alternatives rejetées
- **Reprendre le fond dégradé et la fenêtre arrondie de l'image :** c'est la présentation de la maquette, pas l'outil.
- **Charger Roboto depuis Google :** la démo doit marcher hors ligne, sans ressource extérieure.
- **Framework CSS :** une dépendance pour une seule feuille de style.

## Conséquences
- Sans Roboto sur le poste, la police affichée est celle du système (Segoe UI sous Windows). Pour l'avoir partout, il faudra mettre le fichier de police dans le dépôt.
