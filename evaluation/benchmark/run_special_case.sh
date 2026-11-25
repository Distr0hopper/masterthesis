#!/usr/bin/env bash
# Runs on the load generator: the special case of the compatibility check (cases A-E in
# evaluation/benchmark/README.md), single checks of the case-study edge whose ports both declare a format.
# Controls the system under test over ssh (host alias SUT, default registry-server).
#   evaluation/benchmark/run_special_case.sh            results in evaluation/benchmark/output/special-<date>/
set -euo pipefail
cd "$(dirname "$0")/../.."
SUT=${SUT:-registry-server}
API=${API:-http://registry-server.cloud.descartes.tools:8000}
REPO=${REPO:-2026-ma-julius-arzberger}
OUT=evaluation/benchmark/output/special-$(date +%Y%m%d-%H%M)
mkdir -p "$OUT"

sut() { ssh "$SUT" "cd ~/$REPO && $*"; }
probe() { python3 evaluation/benchmark/compat_probe.py --api "$API" --case "$1" --count "$2" | tee -a "$OUT/$1.jsonl"; }

git log -1 --format='%H %s' > "$OUT/commit.txt"
sut evaluation/benchmark/restore_dataset.sh

echo "== A: format service and backend cold (10 x restart + 1 check)"
for _ in $(seq 1 10); do
  sut "docker compose restart format-service backend >/dev/null 2>&1 && evaluation/benchmark/wait_healthy.sh"
  probe A 1
done

echo "== B: format service warm, backend cache empty (10 x backend restart + 1 check)"
for _ in $(seq 1 10); do
  sut "docker compose restart backend >/dev/null 2>&1 && evaluation/benchmark/wait_healthy.sh"
  probe B 1
done

echo "== C: backend cache warm (100 checks without restart)"
probe C 100

echo "== D: format service stopped (30 checks)"
sut "docker compose stop format-service >/dev/null 2>&1 && docker compose restart backend >/dev/null 2>&1 && evaluation/benchmark/wait_healthy.sh"
probe D 30
sut "docker compose start format-service >/dev/null 2>&1"

echo "== E: format service hangs (10 checks, each may wait for the 30 s timeout)"
# `docker compose pause` does not hang: a paused container refuses connections at once. A
# stand-in takes the service's name on the compose network, accepts every connection and
# never answers - an overloaded service, not a missing one.
sut "docker compose stop format-service >/dev/null 2>&1 && docker run -d --rm --name fs-blackhole \
  --network \$(basename \$PWD)_default --network-alias format-service --entrypoint python component-repository-backend \
  -c 'import socket; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((\"\", 8000)); s.listen(256); held=[]
while True: held.append(s.accept())' >/dev/null && docker compose restart backend >/dev/null 2>&1 && evaluation/benchmark/wait_healthy.sh"
probe E 10
sut "docker rm -f fs-blackhole >/dev/null && docker compose start format-service >/dev/null 2>&1 && docker compose restart backend >/dev/null 2>&1 && evaluation/benchmark/wait_healthy.sh"

echo "done: $OUT"
