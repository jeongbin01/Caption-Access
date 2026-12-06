. /perf/env.sh
exec celery -A app.workers.celery_app worker --loglevel=INFO --concurrency=${PERF_CONCURRENCY:-1} -n perf@%h
