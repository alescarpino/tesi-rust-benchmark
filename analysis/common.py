"""Funzioni condivise da make_tables.py e make_figures.py.

Legge i CSV di results/raw/ (le righe vuote del formato a gruppi vengono ignorate),
raggruppa le ripetizioni e calcola media, deviazione standard e mediana.
I file in raw/ non vengono mai modificati.
"""
import csv
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
TABLES = ROOT / "results" / "tables"
FIGURES = ROOT / "results" / "figures"

LANGS = ["rust", "java", "node"]
LABELS = {"rust": "Rust", "java": "Java", "node": "Node.js"}

# Palette categorica validata (slot 1-3, tema chiaro): il colore segue il linguaggio, sempre lo stesso.
COLORS = {"rust": "#257de0", "java": "#f47230", "node": "#00b894"}
INK = "#191919"      # testo principale
INK_2 = "#666666"    # testo secondario
GRID = "#e4e4e4"

# Criterio di saturazione (stesso per tutti i linguaggi e per entrambi i test):
# un livello di rate è "saturo" se la latenza media supera di SAT_LATENCY_X volte quella
# del livello più basso testato, oppure se almeno SAT_FAILED_PCT % delle richieste fallisce.
SAT_LATENCY_X = 10
SAT_FAILED_PCT = 1.0


def load(name):
    """Legge results/raw/<name>.csv come lista di dizionari; i numeri diventano float."""
    rows = []
    with open(RAW / f"{name}.csv", newline="") as f:
        for r in csv.DictReader(f):
            if not r.get("language"):
                continue
            for k, v in r.items():
                if k in ("language", "test", "timestamp", "k6_env"):
                    continue
                try:
                    r[k] = float(v)
                except (TypeError, ValueError):
                    r[k] = None
            rows.append(r)
    return rows


def group(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[key(r)].append(r)
    return g


def stats(rows, col):
    """media, deviazione standard (campionaria), mediana, minimo, massimo di una colonna."""
    v = [r[col] for r in rows if r.get(col) is not None]
    if not v:
        return dict(mean=None, std=None, median=None, min=None, max=None)
    return dict(
        mean=st.mean(v),
        std=st.stdev(v) if len(v) > 1 else 0.0,
        median=st.median(v),
        min=min(v),
        max=max(v),
    )


def load_curve(rows, lang):
    """Per un test a modello aperto: una riga per rate con le statistiche delle ripetizioni."""
    g = group([r for r in rows if r["language"] == lang], lambda r: r["target_rate"])
    out = []
    for rate in sorted(g):
        rs = g[rate]
        out.append(dict(
            rate=rate, n=len(rs),
            avg=stats(rs, "avg_ms"), p95=stats(rs, "p95_ms"), rps=stats(rs, "req_per_s"),
            cpu=stats(rs, "cpu_avg_pct"), mem=stats(rs, "mem_avg_mib"),
            failed=stats(rs, "failed_pct"), checks=stats(rs, "checks_pct"),
        ))
    return out


def saturation(curve):
    """Restituisce (ultimo rate sano, primo rate saturo) secondo il criterio sopra.
    Il secondo è None se il linguaggio non satura nei rate testati."""
    base = curve[0]["avg"]["mean"]
    last_ok = None
    for lv in curve:
        saturated = lv["avg"]["mean"] > SAT_LATENCY_X * base or lv["failed"]["mean"] >= SAT_FAILED_PCT
        if saturated:
            return last_ok, lv["rate"]
        last_ok = lv["rate"]
    return last_ok, None


def fmt(x, nd=1):
    return "" if x is None else f"{x:.{nd}f}"
