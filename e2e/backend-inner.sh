#!/bin/sh
# Runs INSIDE the one-off E2E container (see e2e/README.md). Test database, Redis DB 5 and a
# private storage folder: the dev database, dev queue and dev uploads are never touched.
set -e
export DATABASE_URL="$(printf '%s' "$DATABASE_URL" | sed 's#/[^/]*$#/caption_access_test#')"
export REDIS_URL=redis://redis:6379/5
export STORAGE_PATH=/tmp/e2e-storage
export CORS_ORIGINS=http://localhost:3100
export APP_BASE_URL=http://localhost:3100
# Large enough for every scenario; the quota scenario fills it for one account (e2e/users.py quota).
export AI_MONTHLY_LIMIT_SECONDS=36000
export MAIL_PROVIDER=outbox MAIL_OUTBOX_DIR=/tmp/e2e-outbox
mkdir -p /tmp/e2e-storage /tmp/e2e-outbox
cd /app
celery -A app.workers.celery_app worker --loglevel=INFO --concurrency=1 -n pw@%h > /tmp/pw-worker.log 2>&1 &
exec uvicorn app.main:app --host 0.0.0.0 --port 8001
