# Atelier de confection : agent de pilotage

Prototype avec données fictives. **Démo locale (Docker) : `docs/installation.md`.** Lire `CLAUDE.md` (règles de travail), `SPEC.md` (périmètre et parcours), `docs/planification.md` (tâches), `docs/adr/` (décisions).

    python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
    pip install -e ".[dev]"
    pytest

Dans une session Claude Code : `/jalon` pour l'état, `/tache 1.1` pour démarrer, `/revue` avant chaque commit.
