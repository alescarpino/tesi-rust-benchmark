#!/usr/bin/env bash
# Test 5 (calcolo puro): 5a preventivo di noleggio e 5b fannkuch-redux, in due fasi.
#  - fase "single": modello chiuso, 1 VU senza pause → costo della singola richiesta;
#  - fase "load":   modello aperto a livelli crescenti di richieste/s → punto di saturazione.
# Prima di ogni serie c'è un warm-up NON registrato (stesso per tutti i linguaggi), così i
# JIT di Java e Node arrivano a regime prima delle misure. Dopo ogni run si aspetta che il
# backend torni a riposo: un backend saturo continua a smaltire le richieste rimaste in coda
# anche dopo che k6 si è fermato, e falserebbe il run successivo.
#
# Tutto si può sovrascrivere da fuori, es.:
#   TESTS=fannkuch PHASES=single LANGS=rust caffeinate -dims ./run_test5_reps.sh
# Compatibile con bash 3.2 (quella di serie su macOS): niente array associativi.
set -euo pipefail

TESTS="${TESTS:-quote fannkuch}"
PHASES="${PHASES:-single load}"
LANGS="${LANGS:-rust java node}"
REPS="${REPS:-5}"
WARMUP="${WARMUP:-15s}"

QUOTE_N_SINGLE="${QUOTE_N_SINGLE:-1000000}"
QUOTE_N_LOAD="${QUOTE_N_LOAD:-100000}"
QUOTE_RATES="${QUOTE_RATES:-10 25 50 100 200 400 600}"

FANNKUCH_N_SINGLE="${FANNKUCH_N_SINGLE:-10}"
FANNKUCH_N_LOAD="${FANNKUCH_N_LOAD:-9}"
FANNKUCH_RATES="${FANNKUCH_RATES:-10 20 30 40 50 60 70}"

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

# nome del CSV in results/raw/ (uno per test e fase, così ogni file ha colonne omogenee)
csv_name_for() {
  case "$1" in
    quote) echo "test5a_quote_$2" ;;
    fannkuch) echo "test5b_fannkuch_$2" ;;
  esac
}

n_for() {
  case "$1-$2" in
    quote-single) echo "$QUOTE_N_SINGLE" ;;
    quote-load) echo "$QUOTE_N_LOAD" ;;
    fannkuch-single) echo "$FANNKUCH_N_SINGLE" ;;
    fannkuch-load) echo "$FANNKUCH_N_LOAD" ;;
  esac
}

rates_for() {
  case "$1" in
    quote) echo "$QUOTE_RATES" ;;
    fannkuch) echo "$FANNKUCH_RATES" ;;
  esac
}

# aspetta che la CPU del container resti sotto il 5% per due campioni consecutivi (max ~10 min)
wait_idle() {
  local container=$1 calm=0 cpu
  for _ in $(seq 1 300); do
    cpu=$(docker stats "$container" --no-stream --format "{{.CPUPerc}}" | tr -d '%')
    if awk -v c="$cpu" 'BEGIN { exit !(c < 5) }'; then
      calm=$((calm + 1))
      [ "$calm" -ge 2 ] && return 0
    else
      calm=0
    fi
  done
  echo "ATTENZIONE: $container non è tornato a riposo, si prosegue comunque"
}

# vero (exit 0) se TUTTI i run di questo linguaggio/rate hanno più del 50% di richieste fallite
collapsed() {
  python3 - "$1" "$2" "$3" "$4" <<'PY'
import csv, sys
csv_test, lang, rate, n = sys.argv[1:]
try:
    rows = [r for r in csv.DictReader(open(f"results/raw/{csv_test}.csv"))
            if r["language"] == lang and r["target_rate"] == rate and r["k6_env"] == f"N={n}"]
except FileNotFoundError:
    rows = []
sys.exit(0 if rows and all(float(r["failed_pct"]) > 50 for r in rows) else 1)
PY
}

for test in $TESTS; do
  script="test5_compute/k6.${test}.js"
  for lang in $LANGS; do
    container=$(container_for "$lang")
    port=$(port_for "$lang")
    for phase in $PHASES; do
      n=$(n_for "$test" "$phase")
      csv_test=$(csv_name_for "$test" "$phase")

      echo "=== warm-up $test $lang (N=$n, $WARMUP, non registrato) ==="
      k6 run -q --vus 1 --duration "$WARMUP" -e BASE_URL="http://localhost:$port" -e N="$n" "$script" > /dev/null || echo "ATTENZIONE: warm-up fallito, si prosegue"
      wait_idle "$container"

      if [ "$phase" = "single" ]; then
        for i in $(seq 1 "$REPS"); do
          echo "=== $test single $lang N=$n run $i/$REPS ==="
          python3 run_benchmark.py --language "$lang" --container "$container" --port "$port" \
            --vus 1 --test "$csv_test" --script "$script" --k6-env "N=$n" || echo "ATTENZIONE: run fallito, si prosegue"
          wait_idle "$container"
        done
      else
        for rate in $(rates_for "$test"); do
          for i in $(seq 1 "$REPS"); do
            echo "=== $test load $lang N=$n rate=$rate req/s run $i/$REPS ==="
            python3 run_benchmark.py --language "$lang" --container "$container" --port "$port" \
              --rate "$rate" --test "$csv_test" --script "$script" --k6-env "N=$n" || echo "ATTENZIONE: run fallito, si prosegue"
            wait_idle "$container"
          done
          if collapsed "$csv_test" "$lang" "$rate" "$n"; then
            echo "=== $lang è collassato a $rate req/s (tutti i run >50% falliti): salto i rate più alti ==="
            break
          fi
        done
      fi
    done
  done
done

echo "Fatto: risultati in results/raw/test5a_quote_*.csv e results/raw/test5b_fannkuch_*.csv"
