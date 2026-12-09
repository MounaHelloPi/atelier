# Serveur factice de la boutique pour la démo locale (tâche 1.9). État en mémoire.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY mock_boutique ./mock_boutique

RUN useradd --create-home --uid 1000 boutique
USER boutique

EXPOSE 8081
CMD ["uvicorn", "mock_boutique.app:app", "--host", "0.0.0.0", "--port", "8081"]
