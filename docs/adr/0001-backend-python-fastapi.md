# ADR 0001 : Backend Python, FastAPI et Pydantic

- **Statut :** Accepté
- **Date :** 2026-11-23

## Contexte
Un seul backend relie l'atelier, les agents IA et la boutique. Les agents appellent des fonctions typées et reçoivent des sorties structurées.

## Décision
Python 3.12, FastAPI, Pydantic v2. Typage complet, `ruff`, `pytest`.

## Alternatives rejetées
- Spring Boot : plus lourd pour un prototype, moins direct pour les agents.
- LangChain au départ : couche d'abstraction inutile ; LangGraph à revoir si les flux se compliquent.

## Conséquences
Contrats d'entrée et de sortie validés par Pydantic. Un seul langage pour backend et agents.
