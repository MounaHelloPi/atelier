# ADR 0072 : Les modèles de secours se voient dans « Paramètres », même sans clé

- **Statut :** Proposé
- **Date :** 2027-01-01
- **Remplace en partie :** ADR 0065 (« Paramètres » ne liste que les modèles dont la clé est donnée)

## Contexte
Sans clé, les modèles de secours n'apparaissaient nulle part à l'écran. La porteuse du projet a cru le 1er janvier 2027 qu'ils n'étaient pas configurés : rien ne disait qu'il manquait une clé.

## Décision
- « Paramètres » a une partie « Modèles de secours gratuits », dans l'ordre d'essai : Gemini, OpenRouter, NVIDIA.
- Avec sa clé, un fournisseur montre ses modèles, avec le bouton « Utiliser », comme avant.
- Sans elle, il porte la mention « Clé manquante », sans bouton « Utiliser ». « Ajouter une clé » donne trois étapes : où la créer, sous quel nom l'enregistrer, relancer l'atelier. Claude suit la même règle.
- L'écran ne montre que le nom de la variable, jamais une clé.

## Alternatives rejetées
- **Saisir la clé à l'écran :** un secret serait enregistré en base, alors que les secrets restent en variables d'environnement. À décider par la porteuse du projet.
- **Une phrase générale « il manque des clés » :** elle ne dit ni laquelle, ni comment faire.

## Conséquences
- Un modèle sans clé reste refusé si sa demande est envoyée à la main (422).
- « Clé donnée » ne veut pas dire « clé valable » : une clé fausse se voit à la première demande.
