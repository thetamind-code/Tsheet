
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# build-essential is only needed if a wheel for one of the crypto/bcrypt
# deps isn't available for this platform; harmless to keep, small image
# either way since it's removed from the final layer via slim base already
# being minimal (no separate multi-stage needed for a pure-Python app).
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Simple healthcheck so `docker compose ps` / orchestrators can see when
# the API is actually ready to serve traffic, not just that the process
# started.
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)" || exit 1

# --workers 2 is a sane default for a small VPS; bump it (or switch to
# gunicorn -k uvicorn.workers.UvicornWorker for more control) once you know
# the box's real CPU count and load.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
