#!/bin/sh
set -e

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  echo "[vendora] running alembic migrations..."
  alembic upgrade head
fi

if [ "${SEED_ON_START:-false}" = "true" ]; then
  echo "[vendora] seeding demo tenant (idempotent)..."
  python /app/scripts/seed.py || echo "[vendora] seed skipped (already present)"
fi

if [ "${ENV:-development}" = "production" ] && [ -z "${WEB_CONCURRENCY:-}" ]; then
  export WEB_CONCURRENCY=2
fi

echo "[vendora] starting API on :${PORT:-8000}"
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers \
  --forwarded-allow-ips='*' \
  --workers "${WEB_CONCURRENCY:-1}" \
  --log-level "${LOG_LEVEL:-info}"
