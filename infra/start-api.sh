#!/bin/sh
set -eu
if [ "${MIGRATE_ON_START:-true}" = true ]; then
    alembic -c backend/alembic.ini upgrade head
fi
exec uvicorn backend.clipflow.main:app --host 0.0.0.0 --port "${PORT:-8000}"
