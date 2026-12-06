#!/bin/sh
# Test frontend for the browser E2E: its own build folder, pointed at the isolated API (:8002).
#   sh e2e/frontend.sh build   # once after code changes
#   sh e2e/frontend.sh start   # serves http://localhost:3100 (never the dev server's .next)
cd "$(dirname "$0")/.." || exit 1
export NEXT_DIST_DIR=.next-e2e NEXT_PUBLIC_API_URL=http://localhost:8002
case "$1" in
  build) exec node node_modules/next/dist/bin/next build ;;
  start) exec node node_modules/next/dist/bin/next start -p 3100 -H 127.0.0.1 ;;
  *) echo "usage: $0 build|start"; exit 2 ;;
esac
