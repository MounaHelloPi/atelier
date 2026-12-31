# ADR 0002 : Base SQLite puis PostgreSQL

- **Statut :** Remplacé par 0048
- **Date :** 2026-11-23

## Contexte
Prototype avec données fictives, puis exploitation réelle.

## Décision
SQLite en phase 0a. SQLAlchemy 2 et Alembic dès le départ, pour passer à PostgreSQL sans réécriture.

## Alternatives rejetées
PostgreSQL dès le départ : installation inutile en prototype.

## Conséquences
Pas de fonction propre à un moteur. Les migrations sont versionnées.
