# ADR 0017 : Démo locale avec Docker Compose, cloud après la démo

- **Statut :** Proposé
- **Date :** 2026-11-30
- **Remplace :** ADR 0007

## Contexte
L'ADR 0007 justifiait un serveur cloud par un gérant distant et un webhook de la boutique. Le gérant n'existe plus et le webhook est retiré (ADR 0018).

## Décision
- Démo sur un poste local, avec Docker Compose. Secours : mode simulé (date simulée, données générées) et vidéo.
- SQLite pour la démo, PostgreSQL ensuite (ADR 0002).
- Hébergement réel, sauvegardes et région : décidés après la démo, avant tout usage réel (autorisation INPDP et avis juridique).

## Alternatives rejetées
Cloud dès la démo : coût et réglages sans bénéfice pour la démo.

## Conséquences
Aucune URL publique nécessaire ; seuls des appels sortants vers la boutique et l'API du modèle.
