# ---- Vendora backend: multi-stage, non-root production image ----------------
# Build context is the repository sub-root `vendora/` so scripts/ ships too:
#   docker build -f backend/Dockerfile -t vendora-backend .
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt


FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH=/app \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
      libpq5 curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 vendora \
    && useradd --system --uid 10001 --gid vendora --create-home vendora

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=vendora:vendora backend/ /app/
COPY --chown=vendora:vendora scripts/ /app/scripts/

RUN mkdir -p /app/var/storage && chown -R vendora:vendora /app/var \
    && chmod +x /app/entrypoint.sh

USER vendora:10001
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status==200 else 1)"

ENTRYPOINT ["/app/entrypoint.sh"]
