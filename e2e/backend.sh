#!/bin/sh
# Starts / stops the isolated backend for the browser E2E (one-off container from the worker image).
#   sh e2e/backend.sh up     # API on http://localhost:8002 + its own Celery worker, test DB only
#   sh e2e/backend.sh down   # stops it (the container is removed; no volume is touched)
cd "$(dirname "$0")/.." || exit 1
case "$1" in
  up)
    # AUTH_EMAIL_PROVIDER=mail: browser tests never call the real Supabase project.
    docker compose run -d --name ca-pw -p 127.0.0.1:8002:8001 -e AUTH_EMAIL_PROVIDER=mail \
      -v "$(pwd)/e2e:/e2e:ro" -v "$(pwd)/backend/tests:/app/tests:ro" \
      --entrypoint sh worker /e2e/backend-inner.sh ;;
  down)
    docker stop ca-pw >/dev/null && docker rm ca-pw >/dev/null && echo "stopped ca-pw" ;;
  users)
    shift; docker exec ca-pw sh -c 'export DATABASE_URL="$(printf %s "$DATABASE_URL" | sed "s#/[^/]*\$#/caption_access_test#")"; export AI_MONTHLY_LIMIT_SECONDS=36000; cd /app && python /e2e/users.py "$@"' sh "$@" ;;
  *) echo "usage: $0 up|down|users ..." ; exit 2 ;;
esac
