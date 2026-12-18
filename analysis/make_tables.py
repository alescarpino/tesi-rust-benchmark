"""Genera le tabelle riassuntive in results/tables/ (CSV + Markdown) dai CSV di results/raw/.

Uso:  analysis/.venv/bin/python analysis/make_tables.py
"""
import csv

from common import (LABELS, LANGS, SAT_FAILED_PCT, SAT_LATENCY_X, TABLES, fmt, group,
                    load, load_curve, saturation, stats)

TABLES.mkdir(parents=True, exist_ok=True)
MD = []  # accumula tutte le tabelle in un unico file Markdown


def write(name, title, header, rows, note=""):
    with open(TABLES / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    MD.append(f"## {title}\n")
    if note:
        MD.append(f"{note}\n")
    MD.append("| " + " | ".join(header) + " |")
    MD.append("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        MD.append("| " + " | ".join(str(c) for c in r) + " |")
    MD.append("")
    print(f"  {name}: {len(rows)} righe")


# ---------- Test 1-3 (modello chiuso: i VU sono il parametro del carico) ----------
CLOSED_HEADER = ["linguaggio", "VU", "n run", "avg ms (media)", "avg ms (dev.std)", "avg ms (mediana)",
                 "p95 ms", "p99 ms", "req/s", "CPU %", "memoria MiB"]


def closed_table(name, title, note=""):
    rows_raw = load(name)
    g = group(rows_raw, lambda r: (r["language"], r["vus"]))
    out = []
    for vus in sorted({k[1] for k in g}):
        for lang in LANGS:
            rs = g.get((lang, vus))
            if not rs:
                continue
            a = stats(rs, "avg_ms")
            out.append([LABELS[lang], int(vus), len(rs), fmt(a["mean"], 2), fmt(a["std"], 2), fmt(a["median"], 2),
                        fmt(stats(rs, "p95_ms")["mean"]), fmt(stats(rs, "p99_ms")["mean"]),
                        fmt(stats(rs, "req_per_s")["mean"]), fmt(stats(rs, "cpu_avg_pct")["mean"]),
                        fmt(stats(rs, "mem_avg_mib")["mean"])])
    write(name, title, CLOSED_HEADER, out, note)


print("Test 1-3")
closed_table("test1_crud", "Test 1 - CRUD", "A 1000 VU c'è un solo run per linguaggio (esplorativo).")
closed_table("test2_heavy_query", "Test 2 - Query pesante",
             "A 999 VU i run sono pochi (2 per linguaggio): non significativo, il DB è il collo di bottiglia.")
closed_table("test3_json_get", "Test 3 - JSON, GET (serializzazione)")
closed_table("test3_json_post", "Test 3 - JSON, POST (deserializzazione)")

# ---------- Test 4 (modello aperto, endpoint con attesa di 100 ms) ----------
print("Test 4")
t4 = load("test4_concurrency")
g = group(t4, lambda r: (r["language"], r["target_rate"]))
out = []
for rate in sorted({k[1] for k in g}):
    for lang in LANGS:
        rs = g.get((lang, rate))
        if not rs:
            continue
        a = stats(rs, "avg_ms")
        out.append([LABELS[lang], int(rate), len(rs), fmt(a["mean"], 1), fmt(a["std"], 1),
                    fmt(stats(rs, "p95_ms")["mean"]), fmt(stats(rs, "req_per_s")["mean"]),
                    fmt(stats(rs, "failed_pct")["mean"], 2), fmt(stats(rs, "dropped_iterations")["mean"], 0),
                    fmt(stats(rs, "cpu_avg_pct")["mean"]), fmt(stats(rs, "mem_avg_mib")["mean"])])
write("test4_concurrency", "Test 4 - Concorrenza (attesa 100 ms)",
      ["linguaggio", "rate req/s", "n run", "avg ms", "avg dev.std", "p95 ms", "req/s serviti",
       "fallite %", "scartate", "CPU %", "memoria MiB"], out,
      "Java non è stato testato a 10000 req/s (cede già a ~2000).")

# ---------- Test 5, fase single ----------
print("Test 5 single")
for name, title in [("test5a_quote_single", "Test 5a - Preventivo, fase single (N = 1.000.000 righe)"),
                    ("test5b_fannkuch_single", "Test 5b - Fannkuch-redux, fase single (N = 10)")]:
    rs_all = load(name)
    base = None
    out = []
    for lang in LANGS:
        rs = [r for r in rs_all if r["language"] == lang]
        a = stats(rs, "avg_ms")
        if lang == "rust":
            base = a["mean"]
        out.append([LABELS[lang], len(rs), fmt(a["mean"], 1), fmt(a["std"], 2), fmt(a["median"], 1),
                    fmt(stats(rs, "p95_ms")["mean"]), fmt(stats(rs, "req_per_s")["mean"], 1),
                    fmt(stats(rs, "cpu_avg_pct")["mean"], 0), fmt(stats(rs, "mem_avg_mib")["mean"], 0),
                    fmt(a["mean"] / base, 2) + "x"])
    write(name, title, ["linguaggio", "n run", "avg ms (media)", "dev.std", "mediana", "p95 ms",
                        "req/s", "CPU %", "memoria MiB", "rispetto a Rust"], out)

# ---------- Test 5, fase load ----------
print("Test 5 load")
sat_rows = []
for name, title, ntxt in [("test5a_quote_load", "Test 5a - Preventivo, fase load", "N = 100.000 righe"),
                          ("test5b_fannkuch_load", "Test 5b - Fannkuch-redux, fase load", "N = 9")]:
    rows_raw = load(name)
    curves = {lang: load_curve(rows_raw, lang) for lang in LANGS}
    rates = sorted({lv["rate"] for c in curves.values() for lv in c})
    out = []
    for rate in rates:
        for lang in LANGS:
            lv = next((x for x in curves[lang] if x["rate"] == rate), None)
            if not lv:
                continue
            out.append([f"{rate:g}", LABELS[lang], lv["n"], fmt(lv["avg"]["mean"]), fmt(lv["avg"]["std"]),
                        fmt(lv["avg"]["median"]), fmt(lv["p95"]["mean"]), fmt(lv["rps"]["mean"]),
                        fmt(lv["failed"]["mean"]),
                        f'{lv["failed"]["min"]:.0f}-{lv["failed"]["max"]:.0f}',
                        fmt(lv["cpu"]["mean"], 0), fmt(lv["mem"]["mean"], 0)])
    write(name, f"{title} ({ntxt})",
          ["rate req/s", "linguaggio", "n run", "avg ms", "avg dev.std", "avg mediana", "p95 ms", "req/s serviti",
           "fallite % (media)", "fallite % (min-max)", "CPU %", "memoria MiB"], out,
          "Le colonne min-max delle richieste fallite mostrano i livelli instabili, dove i run della stessa serie danno esiti diversi.")
    for lang in LANGS:
        ok, bad = saturation(curves[lang])
        top = max(curves[lang], key=lambda lv: lv["rps"]["mean"])
        sat_rows.append([title.split(",")[0], LABELS[lang], f"{ok:g}" if ok else "-",
                         f"{bad:g}" if bad else "non raggiunta", f'{top["rps"]["mean"]:.0f}'])

write("test5_saturazione", "Test 5 - Punto di saturazione per linguaggio",
      ["test", "linguaggio", "ultimo rate sano (req/s)", "primo rate saturo (req/s)", "max req/s serviti"], sat_rows,
      f"Criterio (uguale per tutti): un rate è saturo se la latenza media supera di {SAT_LATENCY_X} volte quella del "
      f"rate più basso, oppure se almeno il {SAT_FAILED_PCT:g}% delle richieste fallisce.")

(TABLES / "tabelle.md").write_text("\n".join(MD))
print(f"Tabelle scritte in {TABLES}")
