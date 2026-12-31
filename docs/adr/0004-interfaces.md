# ADR 0004 : Interface atelier Jinja et HTMX, tableau de bord Streamlit

- **Statut :** Remplacé par 0014
- **Date :** 2026-11-23

## Contexte
Scan au clavier, plan du jour, signalement côté atelier ; consultation depuis le bureau du gérant.

## Décision
Pages serveur Jinja et HTMX pour l'atelier (scan, plan du jour, signalement). Streamlit pour le tableau de bord du gérant, en lecture seule. À réévaluer en phase 0b.

## Alternatives rejetées
Tout en Streamlit : inadapté au scan. Application front séparée : complexité inutile en prototype.

## Conséquences
Deux technologies d'interface. File d'attente hors ligne reportée : le repli papier couvre les pannes.
