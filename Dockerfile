# Image de l'atelier pour la démo locale (tâche 1.9, ADR 0017).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY pyproject.toml constraints.txt ./
COPY src ./src
# `demo` : prénoms fictifs de la semaine de démo (ADR 0030).
# Versions figées : l'image installe exactement ce que la CI a testé.
RUN pip install -c constraints.txt .[demo]
COPY alembic.ini ./
COPY migrations ./migrations

# Service sans droits root ; /data garde l'ancienne base SQLite, pour la reprise.
RUN useradd --create-home --uid 1000 atelier && mkdir /data && chown atelier:atelier /data
USER atelier

EXPOSE 8000
# Premier démarrage : les données de départ prennent jusqu'à une minute (ADR 0049).
HEALTHCHECK --interval=10s --timeout=3s --start-period=180s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# Migrations appliquées à chaque démarrage (sans effet si la base est à jour), puis serveur.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory atelier.main:create_app --host 0.0.0.0 --port 8000"]
