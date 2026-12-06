# Sourced inside the perf containers: TEST database, Redis DB 5, private storage. Never the dev ones.
export DATABASE_URL="$(printf '%s' "$DATABASE_URL" | sed 's#/[^/]*$#/caption_access_test#')"
[ -f /perf/redis.override ] && PERF_REDIS_URL="$(cat /perf/redis.override)"
if [ -n "$PERF_REDIS_URL" ]; then export REDIS_URL="$PERF_REDIS_URL"; else export REDIS_URL="$(printf '%s' "$REDIS_URL" | sed 's#/[0-9]*$#/5#')"; fi
export STORAGE_PATH=/perf/storage
export AI_MONTHLY_LIMIT_SECONDS=360000
export MAIL_PROVIDER=outbox MAIL_OUTBOX_DIR=/tmp/perf-outbox
[ -f /perf/extra.env ] && . /perf/extra.env
case "$DATABASE_URL" in *_test) ;; *) echo "refusing: not the test DB"; exit 1;; esac
case "$REDIS_URL" in */5) ;; *) echo "refusing: not Redis DB 5"; exit 1;; esac
mkdir -p /tmp/perf-outbox
cd /app
