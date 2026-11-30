#!/usr/bin/env bash
# Test 4 (concorrenza): per ogni livello di carico (richieste/s) lancia REPS ripetizioni.
# LANGS, RATES e REPS si possono sovrascrivere da fuori per rilanciare solo una parte, es.:
#   LANGS=node RATES="2000 3000" ./run_test4_reps.sh
# Compatibile con bash 3.2 (quella di serie su macOS): niente array associativi.
set -euo pipefail

RATES="${RATES:-500 1000 2000 3000 5000}"
REPS="${REPS:-5}"
TEST=test4_concurrency

LANGS="${LANGS:-rust java node}"

container_for() {
  case "$1" in
    rust) echo "tesi-benchmark-rust-bench-1" ;;
    java) echo "tesi-benchmark-java-bench-1" ;;
    node) echo "tesi-benchmark-node-bench-1" ;;
  esac
}

port_for() {
  case "$1" in
    rust) echo 3000 ;;
    java) echo 3001 ;;
    node) echo 3002 ;;
  esac
}

for lang in $LANGS; do
  container=$(container_for "$lang")
  port=$(port_for "$lang")
  for rate in $RATES; do
    for i in $(seq 1 "$REPS"); do
      echo "=== $lang rate=$rate req/s run $i/$REPS ==="
      python3 run_benchmark.py \
        --language "$lang" \
        --container "$container" \
        --port "$port" \
        --rate "$rate" \
        --test "$TEST"
    done
  done
done

echo "Fatto: risultati salvati in results/raw/${TEST}.csv"
