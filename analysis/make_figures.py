"""Genera le figure PNG in results/figures/ dai CSV di results/raw/.

Uso:  analysis/.venv/bin/python analysis/make_figures.py

Convenzioni (uguali in tutte le figure):
- un colore fisso per linguaggio (Rust blu, Java arancio, Node.js acqua);
- linee con marcatori, etichetta diretta a fine linea + legenda;
- "x" cava = primo rate saturo secondo il criterio di common.py;
- banda chiara = minimo-massimo delle 5 ripetizioni (mostra i livelli instabili).
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from common import (COLORS, FIGURES, GRID, INK, INK_2, LABELS, LANGS, SAT_FAILED_PCT, SAT_LATENCY_X,
                    group, load, load_curve, saturation, stats)

FIGURES.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 10, "text.color": INK,
    "axes.edgecolor": "#b5b5b5", "axes.labelcolor": INK_2, "axes.titlecolor": INK,
    "xtick.color": INK_2, "ytick.color": INK_2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
})
TIMEOUT_MS = 10_000


def title(ax, text, sub=None):
    ax.set_title(text, loc="left", fontsize=11, fontweight="bold", pad=18 if sub else 8)
    if sub:
        ax.text(0, 1.02, sub, transform=ax.transAxes, fontsize=8.5, color=INK_2, va="bottom")


def label_ends(ax, items, min_gap=24):
    """Etichette dirette a destra dei punti finali; se si sovrappongono le distanzia in verticale."""
    ax.figure.canvas.draw()
    pts = sorted(((ax.transData.transform((x, y))[1], x, y, text, color) for x, y, text, color in items))
    placed, last = [], None
    for ypix, x, y, text, color in pts:
        target = ypix if last is None else max(ypix, last + min_gap)
        placed.append((target - ypix, x, y, text, color))
        last = target
    for dy, x, y, text, color in placed:
        ax.annotate(text, (x, y), xytext=(16, dy), textcoords="offset pixels", fontsize=9,
                    fontweight="bold", color=INK, va="center", annotation_clip=False)


def legend(ax, loc="upper left"):
    handles = [Line2D([0], [0], color=COLORS[l], lw=2, marker="o", ms=5, label=LABELS[l]) for l in LANGS]
    ax.legend(handles=handles, loc=loc, frameon=False, fontsize=9, labelcolor=INK)


def save(fig, name, note=None):
    if note:
        fig.text(0.01, -0.03, note, fontsize=8, color=INK_2, va="top")
    fig.savefig(FIGURES / f"{name}.png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"  {name}.png")


# --------------------------------------------------------------------------------------
# Test 5, fase single: barre del tempo per richiesta
# --------------------------------------------------------------------------------------
def fig_test5_single():
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    specs = [("test5a_quote_single", "5a - Preventivo di noleggio", "1.000.000 righe, 1 VU senza pause"),
             ("test5b_fannkuch_single", "5b - Fannkuch-redux", "N = 10, 1 VU senza pause")]
    for ax, (name, ttl, sub) in zip(axes, specs):
        rows = load(name)
        vals = {l: stats([r for r in rows if r["language"] == l], "avg_ms") for l in LANGS}
        base = vals["rust"]["mean"]
        ymax = max(v["mean"] for v in vals.values())
        for i, l in enumerate(LANGS):
            ax.bar(i, vals[l]["mean"], width=0.55, color=COLORS[l], yerr=vals[l]["std"],
                   error_kw=dict(ecolor=INK_2, lw=1, capsize=3))
            r = vals[l]["mean"] / base
            ratio = "" if l == "rust" else f"  ({r:.2f}x)" if r < 2 else f"  ({r:.1f}x)"
            ax.text(i, vals[l]["mean"] + ymax * 0.025, f"{vals[l]['mean']:.0f} ms{ratio}", ha="center",
                    fontsize=9.5, fontweight="bold", color=INK)
        ax.set_xticks(range(3), [LABELS[l] for l in LANGS], color=INK)
        ax.set_ylim(0, ymax * 1.15)
        ax.set_ylabel("tempo medio per richiesta (ms)")
        ax.grid(axis="x", visible=False)
        title(ax, ttl, sub)
    save(fig, "fig_test5_single", "Media di 5 ripetizioni da 30 s; la barra d'errore è la deviazione standard. "
                                    "Tra parentesi: rapporto rispetto a Rust.")


# --------------------------------------------------------------------------------------
# Test 5, fase load: p95 e % di richieste fallite contro il rate
# --------------------------------------------------------------------------------------
def fig_load(name, fname, ttl, sub, logx):
    rows = load(name)
    curves = {l: load_curve(rows, l) for l in LANGS}
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6))
    ends1, ends2 = [], []
    for l in LANGS:
        c = curves[l]
        x = [lv["rate"] for lv in c]
        p95 = [lv["p95"]["mean"] for lv in c]
        fail = [lv["failed"]["mean"] for lv in c]
        lo = [lv["p95"]["mean"] - lv["p95"]["min"] for lv in c]
        hi = [lv["p95"]["max"] - lv["p95"]["mean"] for lv in c]
        ax1.errorbar(x, p95, yerr=[lo, hi], fmt="none", ecolor=COLORS[l], elinewidth=1.4, capsize=3, alpha=0.55)
        ax1.plot(x, p95, color=COLORS[l], lw=2, marker="o", ms=5, mfc=COLORS[l], mec="white", mew=1)
        ax2.plot(x, fail, color=COLORS[l], lw=2, marker="o", ms=5, mfc=COLORS[l], mec="white", mew=1)
        _, bad = saturation(c)
        if bad is not None:
            i = x.index(bad)
            for ax, ys in ((ax1, p95), (ax2, fail)):
                ax.plot(x[i], ys[i], marker="X", ms=11, mfc="white", mec=COLORS[l], mew=2, zorder=5)
        ends1.append((x[-1], p95[-1], LABELS[l], COLORS[l]))
        ends2.append((x[-1], fail[-1], LABELS[l], COLORS[l]))
    ax1.axhline(TIMEOUT_MS, color=INK_2, lw=1, ls=":")
    ax1.text(0.01, TIMEOUT_MS * 1.12, "timeout 10 s", fontsize=8, color=INK_2, transform=ax1.get_yaxis_transform())
    ax1.set_yscale("log")
    ax1.set_ylabel("latenza p95 (ms, scala log)")
    ax2.set_ylabel("richieste fallite (%)")
    ax2.set_ylim(-3, 105)
    for ax in (ax1, ax2):
        ax.set_xlabel("richieste al secondo (rate imposto)")
        if logx:
            ax.set_xscale("log")
        allx = sorted({lv["rate"] for l in LANGS for lv in curves[l]})
        if logx:
            allx = [v for v in allx if v in (2, 5, 10, 20, 50, 100, 200, 400, 600)]
        ax.set_xticks(allx, [f"{v:g}" for v in allx])
        ax.tick_params(axis="x", labelsize=8.5)
        ax.minorticks_off()
        ax.margins(x=0.06)
    ax1.set_ylim(top=TIMEOUT_MS * 3)
    title(ax1, "Latenza p95", "punto = media di 5 run; barra = min-max dei run")
    title(ax2, "Richieste fallite", "X = primo rate saturo")
    legend(ax2)
    fig.subplots_adjust(wspace=0.28)
    fig.suptitle(f"{ttl}  -  {sub}", x=0.01, ha="left", fontsize=12, fontweight="bold", y=1.04)
    fig.canvas.draw()
    ax1.set_xlim(ax1.get_xlim()[0], ax1.get_xlim()[1])
    label_ends(ax1, ends1)
    label_ends(ax2, ends2)
    save(fig, fname, f"Saturo = latenza media > {SAT_LATENCY_X}x quella del rate più basso, oppure >= {SAT_FAILED_PCT:g}% di richieste fallite. "
                     "Timeout delle richieste: 10 s.")


# --------------------------------------------------------------------------------------
# Test 4: latenza e throughput contro il rate
# --------------------------------------------------------------------------------------
def fig_test4():
    rows = load("test4_concurrency")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6))
    e1, e2 = [], []
    rates = sorted({r["target_rate"] for r in rows})
    for l in LANGS:
        g = group([r for r in rows if r["language"] == l], lambda r: r["target_rate"])
        x = sorted(g)
        avg = [stats(g[k], "avg_ms")["mean"] for k in x]
        rps = [stats(g[k], "req_per_s")["mean"] for k in x]
        for ax, ys in ((ax1, avg), (ax2, rps)):
            ax.plot(x, ys, color=COLORS[l], lw=2, marker="o", ms=5, mfc=COLORS[l], mec="white", mew=1)
        e1.append((x[-1], avg[-1], LABELS[l], COLORS[l]))
        e2.append((x[-1], rps[-1], LABELS[l], COLORS[l]))
    ax2.plot(rates, rates, color=INK_2, lw=1, ls=":")
    ax2.text(rates[1], rates[1] * 0.66, "ideale (servite = richieste)", fontsize=8, color=INK_2, ha="left")
    ax1.set_yscale("log")
    ax1.set_ylabel("latenza media (ms, scala log)")
    ax2.set_ylabel("richieste servite al secondo")
    for ax in (ax1, ax2):
        ax.set_xscale("log")
        ax.set_xlabel("richieste al secondo (rate imposto)")
        ax.set_xticks(rates, [f"{v:g}" for v in rates])
        ax.minorticks_off()
        ax.margins(x=0.08)
    if True:
        ax2.set_yscale("log")
        ax2.set_yticks([500, 1000, 2000, 5000, 10000], ["500", "1000", "2000", "5000", "10000"])
    title(ax1, "Latenza media", "ideale = 100 ms (attesa dell'endpoint)")
    title(ax2, "Throughput servito", "sotto la linea ideale = il server non regge il ritmo")
    legend(ax1, "upper left")
    fig.subplots_adjust(wspace=0.32)
    fig.suptitle("Test 4 - Concorrenza: endpoint che attende 100 ms, senza DB né CPU", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", y=1.04)
    fig.canvas.draw()
    label_ends(ax1, e1)
    label_ends(ax2, e2)
    save(fig, "fig_test4_concorrenza", "Media di 5 ripetizioni da 30 s. Java non è stato testato a 10000 req/s.")


# --------------------------------------------------------------------------------------
# Test 1-3: confronto a barre a 20 VU
# --------------------------------------------------------------------------------------
def fig_test1_3():
    tests = [("test1_crud", "T1 CRUD"), ("test2_heavy_query", "T2 query\npesante"),
             ("test3_json_get", "T3 JSON\nGET"), ("test3_json_post", "T3 JSON\nPOST")]
    metrics = [("avg_ms", "Latenza media (ms)"), ("cpu_avg_pct", "CPU media del backend (%)"),
               ("mem_avg_mib", "Memoria media (MiB)")]
    data = {}
    for name, _ in tests:
        rs = [r for r in load(name) if r["vus"] == 20]
        for l in LANGS:
            data[(name, l)] = [r for r in rs if r["language"] == l]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.3))
    w = 0.26
    for ax, (col, ttl) in zip(axes, metrics):
        top = max(stats(data[(n, l)], col)["mean"] for n, _ in tests for l in LANGS)
        for j, l in enumerate(LANGS):
            xs = [i + (j - 1) * w for i in range(len(tests))]
            vals = [stats(data[(n, l)], col)["mean"] for n, _ in tests]
            ax.bar(xs, vals, width=w * 0.92, color=COLORS[l], label=LABELS[l])
            for x, v in zip(xs, vals):
                ax.text(x, v + top * 0.015, f"{v:.0f}" if v >= 10 else f"{v:.1f}", ha="center", fontsize=7.5, color=INK)
        ax.set_xticks(range(len(tests)), [t for _, t in tests], fontsize=8.5, color=INK)
        ax.set_ylim(0, top * 1.12)
        ax.grid(axis="x", visible=False)
        title(ax, ttl)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[l]) for l in LANGS]
    axes[0].legend(handles, [LABELS[l] for l in LANGS], frameon=False, fontsize=9, loc="upper left")
    fig.suptitle("Test 1-3 - Carico leggero: 20 utenti virtuali, 1 richiesta al secondo ciascuno", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", y=1.04)
    save(fig, "fig_test1_3_confronto", "Media di 10-12 ripetizioni da 30 s per linguaggio (a 20 VU). "
                                        "La variabilità di Java tra i run è riportata nelle tabelle.")


if __name__ == "__main__":
    print("Figure")
    fig_test5_single()
    fig_load("test5a_quote_load", "fig_test5a_load", "Test 5a - Preventivo di noleggio sotto carico",
             "100.000 righe per richiesta", logx=True)
    fig_load("test5b_fannkuch_load", "fig_test5b_load", "Test 5b - Fannkuch-redux sotto carico",
             "N = 9", logx=False)
    fig_test4()
    fig_test1_3()
    print(f"Figure scritte in {FIGURES}")
