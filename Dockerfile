# syntax=docker/dockerfile:1

# ---------- stage 1: build the wheel of the project and of its dependencies ----------
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# dependency metadata first: this layer is rebuilt only when it changes
COPY pyproject.toml README.md LICENSE MANIFEST.in CHANGELOG.md ./
COPY src ./src
RUN pip wheel --wheel-dir /wheels .

# ---------- stage 2: small runtime image without build tools ----------
FROM python:3.11-slim AS runtime

LABEL org.opencontainers.image.title="employee-manager" \
      org.opencontainers.image.description="Employee accounting REST API (variant 6)" \
      org.opencontainers.image.version="1.0.0" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/Young-glow/prof_python"

# Only non-secret defaults. API_TOKEN and other secrets are passed at run time
# (docker run --env-file .env / -e API_TOKEN=...), never baked into the image.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    LOG_LEVEL=INFO \
    DATABASE_URL=sqlite:////app/data/employees.db

WORKDIR /app

# unprivileged user that owns only the data directory
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app/data \
    && chown app:app /app/data

COPY --from=builder /wheels /wheels
RUN pip install --no-index --find-links=/wheels employee-manager \
    && rm -rf /wheels

# Alembic migrations are applied automatically when the container starts
COPY alembic.ini ./
COPY migrations ./migrations

USER app

VOLUME ["/app/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn employee_api.api:app --host 0.0.0.0 --port 8000 --no-access-log"]
