# ADR 0007 : Hébergement cloud, région à choisir en phase 0b

- **Statut :** Remplacé par 0017
- **Date :** 2026-11-23

## Contexte
Le gérant surveille depuis un bureau hors de l'atelier. La boutique doit pouvoir joindre l'atelier (webhook).

## Décision
Serveur cloud accessible depuis l'atelier et le bureau, HTTPS obligatoire, Docker Compose, sauvegardes quotidiennes chiffrées. L'hébergeur et sa région sont choisis en phase 0b, après vérification des règles de transfert hors de Tunisie (autorisation INPDP si les données quittent le pays). Repli papier en cas de coupure internet à l'atelier.

## Alternatives rejetées
PC de l'atelier avec réseau privé : écarté, le gérant veut un accès direct et le webhook demande une URL publique.

## Conséquences
En phase 0a, tout tourne en local avec des données fictives. Aucune donnée réelle avant le choix de l'hébergeur.
