#!/usr/bin/env bash
# Runs on the system under test: restores the fixed data set of the stress test and
# restarts the backend, so every run starts from the same state (empty caches, same data).
#   benchmark/restore_dataset.sh [dump]      default ~/dataset-2026-11-19.dump
set -euo pipefail
DUMP=${1:-$HOME/dataset-2026-11-19.dump}
cd "$(dirname "$0")/.."

docker compose stop backend login-code-purge >/dev/null 2>&1
docker compose exec -T postgres psql -q -U moveapps -d postgres \
  -c "DROP DATABASE component_repository" -c "CREATE DATABASE component_repository OWNER moveapps"
docker compose exec -T postgres pg_restore -U moveapps -d component_repository --no-owner < "$DUMP"
docker compose start backend login-code-purge >/dev/null 2>&1
benchmark/wait_healthy.sh
