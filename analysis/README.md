# Analisi dei risultati

Legge i CSV di `results/raw/` (mai modificati) e produce tabelle e figure.

## Come si esegue
```bash
python3 -m venv analysis/.venv                      # solo la prima volta
analysis/.venv/bin/pip install -r analysis/requirements.txt
analysis/.venv/bin/python analysis/make_tables.py   # -> results/tables/
analysis/.venv/bin/python analysis/make_figures.py  # -> results/figures/
```

## File
| File | Cosa fa |
|---|---|
| `common.py` | lettura dei CSV (le righe vuote vengono ignorate), statistiche, colori, criterio di saturazione |
| `make_tables.py` | una tabella per test (CSV + `tabelle.md` unico): media, deviazione standard, mediana, n run |
| `make_figures.py` | 5 figure PNG a 200 dpi |

## Figure
| Figura | Contenuto |
|---|---|
| `fig_test5_single.png` | tempo per richiesta del 5a e del 5b (barre, rapporto rispetto a Rust) |
| `fig_test5a_load.png`, `fig_test5b_load.png` | latenza p95 e % di richieste fallite contro il rate, con il primo rate saturo |
| `fig_test4_concorrenza.png` | latenza e throughput servito contro il rate |
| `fig_test1_3_confronto.png` | latenza, CPU e memoria a 20 VU nei Test 1-3 |

## Criterio di saturazione (uguale per tutti)
Un rate è **saturo** se la latenza media supera di 10 volte quella del rate più basso testato,
oppure se almeno l'1% delle richieste fallisce. Le soglie sono in `common.py`
(`SAT_LATENCY_X`, `SAT_FAILED_PCT`).

## Colori
Un colore fisso per linguaggio in tutte le figure: Rust blu, Java arancio, Node.js acqua
(palette categorica validata per daltonismo; arancio e acqua hanno contrasto basso sul bianco,
per questo ogni linea ha anche l'etichetta diretta).
