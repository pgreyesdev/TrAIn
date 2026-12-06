# Backend image (T13). Built from the repository root, as docker-compose.yml does:
#   docker compose up -d --build backend
# The backend imports the simulator (train_datos/simulador) to compute layer 3 and the
# AI engine (ml/). The trained models are not in the default image: docker-compose.yml
# mounts ml/artifacts/ (train them first with `python -m ml.train`).
#
# Stage "fly" (fly.toml, docs/despliegue_fly.md) also copies the three trained models
# from ml/artifacts/*.joblib in the local build context. They never go to git: they
# only travel to Fly's private registry inside the image.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/backend

COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY train_datos/simulador /srv/train_datos/simulador
COPY train_datos/catalogo /srv/train_datos/catalogo
COPY ml/*.py /srv/ml/
COPY backend/app ./app

RUN useradd --create-home train
USER train
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Fly.io: same image plus the models. Fails here if ml/artifacts/ has no .joblib files.
FROM base AS fly
COPY --chown=train ml/artifacts/*.joblib /srv/ml/artifacts/

# Default target (docker compose): the base image, models mounted as a volume.
FROM base AS local
