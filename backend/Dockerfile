ARG DOCKER_REGISTRY=docker.io
FROM ${DOCKER_REGISTRY}/library/python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/workspace/backend

WORKDIR /workspace

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements-docker.txt /tmp/requirements.txt
RUN python -m pip install --upgrade pip setuptools wheel \
    && python -m pip install -r /tmp/requirements.txt

COPY .land_platform /workspace/.land_platform
COPY backend /workspace/backend

RUN mkdir -p \
    /workspace/backend/static/uploads \
    /workspace/backend/static/results \
    /workspace/backend/static/heatmaps \
    /workspace/runtime

EXPOSE 8000

CMD ["python", "backend/main.py"]
