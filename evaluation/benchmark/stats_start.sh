#!/usr/bin/env bash
# Runs on the system under test: records `docker stats` every ~5 s (one JSON line per
# container, prefixed with the unix time) to ~/stats-<name>.log until stats_stop.sh.
# Detached with all output redirected, so the ssh call that starts it returns at once.
#   evaluation/benchmark/stats_start.sh <name>
set -euo pipefail
name=$1
nohup sh -c 'while true; do t=$(date +%s); docker stats --no-stream --format "{{json .}}" | sed "s/^/$t /"; sleep 3; done' \
  > "$HOME/stats-$name.log" 2>&1 < /dev/null &
echo $! > "$HOME/stats.pid"
