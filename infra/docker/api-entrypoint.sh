#!/bin/sh
set -eu

role="${1:-api}"

case "$role" in
  api)
    echo "[boombuble] running database migrations…"
    alembic upgrade head
    workers="${UVICORN_WORKERS:-2}"
    echo "[boombuble] starting API (workers=${workers})…"
    exec uvicorn boombuble.api.main:app \
      --host 0.0.0.0 \
      --port 8000 \
      --workers "${workers}"
    ;;
  worker)
    echo "[boombuble] starting Arq worker…"
    exec arq boombuble.worker.WorkerSettings
    ;;
  migrate)
    echo "[boombuble] migrations only…"
    exec alembic upgrade head
    ;;
  *)
    echo "usage: api-entrypoint.sh [api|worker|migrate]" >&2
    exit 1
    ;;
esac
