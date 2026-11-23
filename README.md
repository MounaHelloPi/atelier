# Atelier de confection : système multi-agent

Phase 0a : prototype avec données fictives. Lire `CLAUDE.md` (règles de travail), `SPEC.md` (périmètre et jalons), `docs/planification.md` (tâches), `docs/adr/` (décisions).

    python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
    pip install -e ".[dev]"
    pytest

Dans une session Claude Code : `/jalon` pour l'état, `/tache 0.1` pour démarrer, `/revue` avant chaque commit.
