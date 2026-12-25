#!/bin/sh
# Démarrage chez l'hébergeur (`render.yaml`, ADR 0057), mêmes étapes que `compose.yaml`. Un script,
# car Render ne lit pas les guillemets d'une commande : il la cherche alors comme un seul mot.
set -e
alembic upgrade head
python -m atelier.starting_data --si-vide
exec uvicorn --factory atelier.main:create_app --host 0.0.0.0 --port 8000
