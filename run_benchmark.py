#!/usr/bin/env python3
"""Orchestra un run completo: metriche + k6, e accoda una riga aggregata al CSV dei risultati."""

import argparse
import subprocess
import time
import json
import csv
import re
import os
from datetime import datetime, timezone


METRICS_SCRIPT = "test1_crud/collect_metrics.sh"
RAW_METRICS_CSV = "metrics.csv"
K6_SUMMARY_JSON = "summary.json"


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", required=True, help='es. "rust", "java", "node"')
    parser.add_argument("--container", required=True, help="nome del container Docker del backend da campionare")
    parser.add_argument("--db-container", default="tesi-benchmark-db-1", help="nome del container Postgres da campionare (default: tesi-benchmark-db-1)")
    parser.add_argument("--port", required=True, type=int, help="porta host su cui il backend risponde")
    load = parser.add_mutually_exclusive_group(required=True)
    load.add_argument("--vus", type=int, help="numero di utenti virtuali k6 per questo run (modello chiuso, Test 1-3)")
    load.add_argument("--rate", type=int, help="richieste/s fisse da inviare (modello aperto, Test 4): passato a k6 come RATE, senza --vus")
    parser.add_argument("--test", required=True, help='es. "test1_crud", "test2_heavy_query" — determina anche il nome del CSV in results/raw/')
    parser.add_argument("--script", default=None, help='path allo script k6 da eseguire; default: "{test}/k6.script.js". Usarlo quando più varianti di un test condividono la stessa cartella (es. test3_json/k6.get.js, test3_json/k6.post.js)')
    parser.add_argument("--k6-env", action="append", default=[], metavar="CHIAVE=VALORE", help='variabile extra passata a k6 con -e, ripetibile (es. --k6-env N=1000000 per il Test 5); viene salvata nella colonna k6_env del CSV')
    return parser.parse_args()


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_mem_mib(mem_usage: str) -> float:
  
    used = mem_usage.split("/")[0].strip()
    match = re.match(r"([\d.]+)\s*(Mi?B|Gi?B)", used)
    if not match:
        return 0.0
    value, unit = float(match.group(1)), match.group(2)
    return value * 1024 if unit.startswith("G") else value


def next_run_id(results_csv: str, language: str, test: str, rate=None, k6_env="") -> int:
    if not os.path.exists(results_csv):
        return 1
    with open(results_csv, newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["language"] == language and r["test"] == test]
    # nel Test 4 la numerazione riparte per ogni livello di carico
    if rate is not None:
        rows = [r for r in rows if r.get("target_rate") == str(rate)]
    # nel Test 5 riparte anche per ogni combinazione di parametri (es. N=1000000)
    if k6_env:
        rows = [r for r in rows if r.get("k6_env") == k6_env]
    return len(rows) + 1


def main():
    args = parse_args()
    language = args.language
    test_name = args.test
    k6_script = args.script or f"{test_name}/k6.script.js"
    results_csv = f"results/raw/{test_name}.csv"
    base_url = f"http://localhost:{args.port}"

    if os.path.exists(RAW_METRICS_CSV):
        os.remove(RAW_METRICS_CSV)

    # avvia il campionamento CPU/memoria
    metrics_proc = subprocess.Popen(["bash", METRICS_SCRIPT, args.container, args.db_container])
    time.sleep(1)  # margine perché il loop scriva almeno l'header prima che parta k6

    if os.path.exists(K6_SUMMARY_JSON):
        os.remove(K6_SUMMARY_JSON)  # evita di leggere il summary di un run precedente
    try:
        # lancia k6 in primo piano, 
        # con --rate NON si passa --vus: il flag da riga di comando sovrascriverebbe lo
        # scenario constant-arrival-rate dello script, riportandolo a un modello chiuso
        load_args = ["-e", f"RATE={args.rate}"] if args.rate is not None else ["--vus", str(args.vus)]
        extra_env = [arg for kv in args.k6_env for arg in ("-e", kv)]
        start_ts = now_iso()
        # niente check=True: un backend saturo può far uscire k6 con errore, ma il run va
        # registrato lo stesso (failed_pct alta) e non deve interrompere l'intera serie
        k6_proc = subprocess.run(
            [
                "k6", "run", k6_script,
                "--log-output=none",  # niente un WARN per ogni richiesta in timeout
                "-e", f"BASE_URL={base_url}",
                *load_args,
                *extra_env,
                f"--summary-export={K6_SUMMARY_JSON}",
            ],
        )
        end_ts = now_iso()
        if k6_proc.returncode != 0:
            print(f"ATTENZIONE: k6 è uscito con codice {k6_proc.returncode}, provo a registrare il run")
    finally:
        # ferma il campionamento metriche
        metrics_proc.terminate()
        metrics_proc.wait()

    # 4. legge i risultati di k6
    if not os.path.exists(K6_SUMMARY_JSON):
        raise SystemExit("k6 non ha prodotto il summary: run non registrato")
    with open(K6_SUMMARY_JSON) as f:
        summary = json.load(f)
    m = summary["metrics"]
    avg_ms = m["http_req_duration"]["avg"]
    p90_ms = m["http_req_duration"]["p(90)"]
    p95_ms = m["http_req_duration"]["p(95)"]
    p99_ms = m["http_req_duration"].get("p(99)", "")
    req_per_s = m["http_reqs"]["rate"]
    passes = m["checks"]["passes"]
    fails = m["checks"]["fails"]
    checks_pct = 100 * passes / (passes + fails) if (passes + fails) else 0.0
    # metriche utili nel modello aperto: richieste fallite e iterazioni che k6 non è
    # riuscito a far partire (né il server né k6 hanno tenuto il ritmo richiesto)
    failed_pct = 100 * m["http_req_failed"]["value"]
    dropped = m.get("dropped_iterations", {}).get("count", 0)
    # VU attivi al picco (≈ richieste in volo), non quelli solo preallocati (vus_max)
    max_vus = m.get("vus", {}).get("max", args.vus)

    # 5. legge le metriche di sistema (backend E db)
    cpu_values, mem_values = [], []
    db_cpu_values, db_mem_values = [], []
    with open(RAW_METRICS_CSV, newline="") as f:
        reader = csv.reader(f)
        next(reader)  # salta l'header
        for ts, backend_cpu, backend_mem, db_cpu, db_mem in reader:
            if start_ts <= ts <= end_ts:
                cpu_values.append(float(backend_cpu.strip("%")))
                mem_values.append(parse_mem_mib(backend_mem))
                db_cpu_values.append(float(db_cpu.strip("%")))
                db_mem_values.append(parse_mem_mib(db_mem))

    cpu_avg = sum(cpu_values) / len(cpu_values) if cpu_values else 0.0
    mem_avg = sum(mem_values) / len(mem_values) if mem_values else 0.0
    db_cpu_avg = sum(db_cpu_values) / len(db_cpu_values) if db_cpu_values else 0.0
    db_mem_avg = sum(db_mem_values) / len(db_mem_values) if db_mem_values else 0.0

    # 6. accoda la riga al CSV dei risultati 
    os.makedirs(os.path.dirname(results_csv), exist_ok=True)
    is_new_file = not os.path.exists(results_csv)
    k6_env = " ".join(args.k6_env)
    run_id = next_run_id(results_csv, language, test_name, args.rate, k6_env)

    header = [
        "language", "test", "run_id", "timestamp", "vus",
        "avg_ms", "p90_ms", "p95_ms", "p99_ms",
        "req_per_s", "checks_pct", "cpu_avg_pct", "mem_avg_mib",
        "db_cpu_avg_pct", "db_mem_avg_mib",
        "samples_in_window",
    ]
    row = [
        language, test_name, run_id, start_ts, max_vus,
        round(avg_ms, 3), round(p90_ms, 3), round(p95_ms, 3),
        round(p99_ms, 3) if p99_ms != "" else "",
        round(req_per_s, 3), round(checks_pct, 2),
        round(cpu_avg, 3), round(mem_avg, 3),
        round(db_cpu_avg, 3), round(db_mem_avg, 3),
        len(cpu_values),
    ]
    # colonne extra solo per i test a modello aperto: i CSV dei Test 1-3 restano invariati
    if args.rate is not None:
        header += ["target_rate", "dropped_iterations", "failed_pct"]
        row += [args.rate, dropped, round(failed_pct, 3)]
    # parametri extra (Test 5): colonna presente solo nei CSV dei test che li usano
    if k6_env:
        header += ["k6_env"]
        row += [k6_env]

    with open(results_csv, "a", newline="") as f:
        writer = csv.writer(f)
        if is_new_file:
            writer.writerow(header)
        writer.writerow(row)

    load_desc = f"rate={args.rate} req/s" if args.rate is not None else f"vus={args.vus}"
    print(f"Run #{run_id} ({language}, {load_desc}) salvato in {results_csv}")
    print(f"  latenza: avg={avg_ms:.2f}ms p90={p90_ms:.2f}ms p95={p95_ms:.2f}ms")
    print(f"  throughput={req_per_s:.2f} req/s   checks={checks_pct:.1f}%")
    if args.rate is not None:
        print(f"  richiesti={args.rate} req/s   dropped={dropped}   falliti={failed_pct:.2f}%   vus_attivi_max={max_vus}")
    print(f"  backend: cpu_avg={cpu_avg:.2f}%   mem_avg={mem_avg:.2f}MiB")
    print(f"  db:      cpu_avg={db_cpu_avg:.2f}%   mem_avg={db_mem_avg:.2f}MiB   ({len(cpu_values)} campioni nella finestra)")


if __name__ == "__main__":
    main()
