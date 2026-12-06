#!/bin/sh
# Host-side helper for `perf_ai faults`: performs the actions the scenario asks for through /perf/flags.
# Only touches the perf containers (ca-perf-*) — never the dev stack.
F="$(dirname "$0")/flags"
export MSYS_NO_PATHCONV=1
while :; do
  for req in "$F"/*.request; do
    [ -e "$req" ] || continue
    a=$(basename "$req" .request); mv "$req" "$req.taken"
    echo "$(date +%T) $a"
    case "$a" in
      restart-worker) docker restart ca-perf-worker >/dev/null ;;
      recover-stale) sleep 75; docker exec ca-perf-worker sh -c '. /perf/env.sh >/dev/null; AI_STALE_AFTER_SECONDS=60 AI_QUEUED_STALE_AFTER_SECONDS=60 python -c "from app.workers.ai_tasks import recover_stale_jobs; print(recover_stale_jobs())"' ;;
      send-task-*) id=${a#send-task-}; docker exec ca-perf-worker sh -c ". /perf/env.sh >/dev/null; python -c \"from app.workers.ai_tasks import process_job; print(process_job.delay('$id').id)\"" ;;
      stop-redis) docker stop ca-perf-redis >/dev/null ;;
      start-redis) docker start ca-perf-redis >/dev/null ;;
      hide-file) k=$(cat "$F/storage.key"); docker exec ca-perf-api2 sh -c "mv /perf/storage/$k /perf/storage/$k.hidden" ;;
      unhide-file) k=$(cat "$F/storage.key"); docker exec ca-perf-api2 sh -c "mv /perf/storage/$k.hidden /perf/storage/$k" ;;
    esac
    touch "$F/$a.done"
  done
  sleep 1
done
