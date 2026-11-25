#!/usr/bin/env bash
# Runs on the load generator: one measurement series of the stress test (Phase 4 in
# evaluation/benchmark/README.md). Per load level and run: restore the data set on the system under test,
# record docker stats there and vmstat here, run Locust for warm-up + measurement in one go
# (the analysis cuts off the warm-up from the full history).
#   evaluation/benchmark/run_series.sh "1 10 50 100 250 500 1000" 5
# Start it inside tmux, so a dropped ssh session does not end the series.
set -euo pipefail
cd "$(dirname "$0")/../.."
LEVELS=${1:-"1 10 50 100 250 500 1000"}
RUNS=${2:-5}
SUT=${SUT:-registry-server}
# through nginx, as clients reach the API: uvicorn directly closes idle keep-alive
# connections after 5 s, which races with the 1-5 s think time and drops requests
API=${API:-http://registry-server.cloud.descartes.tools:8080/api}
REPO=${REPO:-2026-ma-julius-arzberger}
DURATION=${DURATION:-7m}      # 2 min warm-up + 5 min measurement
SPAWN_RATE=${SPAWN_RATE:-10}
PROCESSES=${PROCESSES:-4}
LOCUST=${LOCUST:-$HOME/locust-venv/bin/locust}
OUT=${OUT:-benchmark/output/series-$(date +%Y%m%d-%H%M)}
mkdir -p "$OUT"

sut() { ssh "$SUT" "cd ~/$REPO && $*"; }

{
  echo "commit: $(git log -1 --format='%H %s')"
  echo "sut commit: $(sut git log -1 --format=%H)"
  echo "levels: $LEVELS"; echo "runs: $RUNS"; echo "duration: $DURATION"
  echo "spawn rate: $SPAWN_RATE"; echo "processes: $PROCESSES"
  echo "locust: $($LOCUST --version 2>&1 | head -1)"
  echo "started: $(date -Iseconds)"
} > "$OUT/series.txt"

for users in $LEVELS; do
  for run in $(seq 1 "$RUNS"); do
    name="u${users}-r${run}"
    echo "== $name $(date +%H:%M:%S)"
    sut evaluation/benchmark/restore_dataset.sh
    sut evaluation/benchmark/stats_start.sh "$name"
    vmstat -t 5 > "$OUT/$name-vmstat.log" & vmstat_pid=$!
    LOADTEST_RAW_PREFIX="$OUT/$name" "$LOCUST" -f evaluation/benchmark/locustfile.py --host "$API" --headless --processes "$PROCESSES" \
      -u "$users" -r "$SPAWN_RATE" -t "$DURATION" --only-summary \
      --csv "$OUT/$name" --csv-full-history > "$OUT/$name-locust.log" 2>&1 || echo "locust exited with $? ($name)"
    kill "$vmstat_pid" 2>/dev/null || true
    sut evaluation/benchmark/stats_stop.sh
    scp -q "$SUT:~/stats-$name.log" "$OUT/$name-docker-stats.log" && sut "rm -f ~/stats-$name.log"
  done
done
echo "finished: $(date -Iseconds)" >> "$OUT/series.txt"
echo "done: $OUT"
