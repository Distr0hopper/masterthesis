#!/usr/bin/env bash
# Runs on the system under test: waits until the backend answers /health (at most 90 s).
set -euo pipefail
for _ in $(seq 1 90); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8000/health)" = 200 ] && exit 0
  sleep 1
done
echo "backend not healthy after 90 s" >&2
exit 1
