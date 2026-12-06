# Caption Access API / worker image (same image, different command).
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app

# FFmpeg is needed by the AI worker (STEP 06+).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
# The `ai` extra holds the local model runtimes; model files go to the /models volume, not the image.
RUN pip install ".[ai]"

COPY alembic.ini ./
COPY alembic ./alembic

# Never run as root. /data (files) and /models (AI model cache) are volumes owned by appuser.
ENV AI_MODEL_DIR=/models     HF_HUB_DISABLE_TELEMETRY=1
RUN useradd --create-home --uid 10001 appuser     && mkdir -p /data /models     && chown appuser /data /models
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

# Dev image adds test tools; source is bind-mounted by docker-compose.
FROM base AS dev
USER root
COPY tests ./tests
RUN pip install ".[ai,dev]"
USER appuser
