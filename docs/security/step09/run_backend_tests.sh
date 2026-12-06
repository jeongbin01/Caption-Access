#!/bin/sh
# STEP 09-11 백엔드 회귀: 그룹별로 순차 실행하고 로그를 호스트(docs/security/step09/backend/)에 바로 씁니다.
# 컨테이너 ca-pw 안에서 실행하며, 통합 그룹은 테스트 DB(caption_access_test)·Redis DB 5·임시 저장소만 씁니다.
# 이미 PASS로 기록된 그룹(summary.txt)은 다시 실행하지 않으므로 중단 뒤 그대로 다시 실행하면 이어집니다.
#   sh docs/security/step09/run_backend_tests.sh
cd "$(dirname "$0")" || exit 1
OUT=${OUT:-backend}
mkdir -p "$OUT"
SUM="$OUT/summary.txt"
touch "$SUM"

INT_ENV='export RUN_INTEGRATION=1 REDIS_URL=redis://redis:6379/5 STORAGE_PATH=/tmp/pytest-storage
export DATABASE_URL="$(printf %s "$DATABASE_URL" | sed "s#/[^/]*\$#/caption_access_test#")"
case "$DATABASE_URL" in *_test) ;; *) echo "테스트 DB가 아님: 중단"; exit 99 ;; esac
mkdir -p /tmp/pytest-storage'

run() { # name timeout_seconds integration(0|1) pytest-args...
  name=$1; to=$2; integ=$3; shift 3
  if grep -q "^$name PASS" "$SUM"; then echo "skip $name (이미 PASS)"; return; fi
  log="$OUT/$name.log"
  echo "# $name 시작 $(date -u +%FT%TZ) timeout=${to}s args=$*" > "$log"
  if [ "$integ" = 1 ]; then pre="$INT_ENV"; else pre='unset RUN_INTEGRATION'; fi
  start=$(date +%s)
  docker exec ca-pw sh -c "$pre
cd /app && exec timeout -k 30 $to python -m pytest -p no:cacheprovider -q -rfEs --durations=5 $*" >> "$log" 2>&1
  rc=$?
  secs=$(( $(date +%s) - start ))
  tail_line=$(grep -E '(passed|failed|error|skipped|no tests ran)' "$log" | tail -1)
  case $rc in 0) st=PASS ;; 124|137) st=TIMEOUT ;; *) st=FAIL ;; esac
  echo "$name $st rc=$rc ${secs}s | $tail_line | $(date -u +%FT%TZ)" >> "$SUM"
  echo "$name $st rc=$rc ${secs}s | $tail_line"
}

# 1) 단위: 통합 전용 테스트는 건너뜀
run unit 3000 0 tests
# 2) 서비스 연결(PostgreSQL·Redis 실제 연결)
run int-services 900 1 tests/test_integration_services.py
# 3) DB·API 통합: 파일별
for f in schema constraints rls migration_safety me_db settings_api projects_api media_api \
         auth_api auth_emails auth_link auth_supabase ai_jobs idor_sweep csrf_sweep data_lifecycle; do
  run "int-$f" 1500 1 "tests/db/test_$f.py"
done
echo "done $(date -u +%FT%TZ)"
