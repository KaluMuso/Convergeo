# syntax=docker/dockerfile:1

# Multi-stage API image for Vergeo5 (build context: repo root)
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

WORKDIR /app

COPY services/api/pyproject.toml services/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY services/api/ ./
RUN uv sync --frozen --no-dev

FROM python:3.12-slim-bookworm AS runtime

ARG GIT_SHA=unknown
ARG API_IMAGE_TAG=unknown

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    GIT_SHA=${GIT_SHA} \
    API_IMAGE_TAG=${API_IMAGE_TAG}

LABEL org.opencontainers.image.revision="${GIT_SHA}"

RUN groupadd --system vergeo && useradd --system --gid vergeo --create-home vergeo

WORKDIR /app

COPY --from=builder --chown=vergeo:vergeo /app /app

USER vergeo

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"]

# Worker count comes from WEB_CONCURRENCY (uvicorn reads it when --workers is absent), so it
# can be tuned in infra/.env without rebuilding the image. Each worker holds up to
# SUPABASE_DB_POOL_MAX database connections: total = WEB_CONCURRENCY x SUPABASE_DB_POOL_MAX.
ENV WEB_CONCURRENCY=2

# Idle keep-alive connections must outlive the reverse proxy's. Caddy's reverse_proxy keeps idle
# upstream connections for 2 minutes by default, while uvicorn closes them after 5 seconds.
# A request that Caddy sends down a connection uvicorn just closed fails with "EOF" and Caddy
# answers 502 without the API ever seeing the call. 125 s is past Caddy's 120 s, so the proxy
# is always the side that closes. uvicorn reads this variable on every start command (the
# default CMD below and the staging redeploy script's own command).
ENV UVICORN_TIMEOUT_KEEP_ALIVE=125

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
