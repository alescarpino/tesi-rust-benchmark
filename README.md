# Benchmark Rust vs Java vs Node.js - Tesi

Confronto delle prestazioni di tre backend HTTP funzionalmente equivalenti, con lo stesso
database PostgreSQL e gli stessi limiti di risorse:

| Linguaggio | Stack | Porta host |
|---|---|---|
| **Rust** | axum + sqlx + tokio | 3000 |
| **Java** | Spring Boot 3.5 (Tomcat) + JDBC, JDK 25 | 3001 |
| **Node.js** | Fastify 5 + pg, Node 22 | 3002 |

Ogni container (backend e database) ha **1 CPU e 512 MB**. Il carico è generato con
[k6](https://k6.io); CPU e memoria di backend e DB sono campionate con `docker stats`.

## Test

| Test | Cartella | Cosa isola | Carico |
|---|---|---|---|
| 1 - CRUD | `test1_crud/` | costo base di una richiesta con DB | 20 VU, 1 richiesta/s ciascuno |
| 2 - Query pesante | `test2_heavy_query/` | peso del DB rispetto al linguaggio | 20 e 999 VU |
| 3 - JSON | `test3_json/` | serializzazione (GET) e deserializzazione (POST) di 1000 righe | 20 VU |
| 4 - Concorrenza | `test4_concurrency/` | modello di esecuzione (endpoint che attende 100 ms, senza DB né CPU) | rate fisso, 500-10000 req/s |
| 5a - Preventivo | `test5_compute/k6.quote.js` | calcolo CPU-bound con molte allocazioni (N righe, sconti, IVA), senza DB | single (1 VU) e load (rate crescente) |
| 5b - Fannkuch-redux | `test5_compute/k6.fannkuch.js` | calcolo numerico puro (benchmark standard) | single e load |

Il Test 5 ha due fasi: **single** (1 VU senza pause: costo di una richiesta) e **load**
(modello aperto a rate crescenti: punto di saturazione). Ogni risposta viene confrontata con un
checksum noto, per garantire che i tre backend eseguano lo stesso calcolo.

Endpoint di ogni backend: `GET/POST /items`, `GET /reports/revenue-by-branch`,
`GET /reports/contract-rows-detailed`, `POST /contract-rows/validate`,
`GET /concurrency/wait/:ms`, `GET /compute/quote/:n`, `GET /compute/fannkuch/:n`.

## Struttura del repository

```
tesi-benchmark/
├── implementation/        i tre backend (rust/, java/, node/), ognuno con il proprio Dockerfile
├── infra/postgres/        schema.sql e seed.sql (eseguiti all'avvio del database)
├── docker-compose.yml     database + i tre backend, con i limiti di risorse
├── test1_crud/ ... test5_compute/   script k6 di ogni test
├── run_benchmark.py       esegue UN run: avvia il campionamento, lancia k6, scrive una riga nel CSV
├── run_test1_reps.sh      ripetizioni del Test 1
├── run_test4_reps.sh      ripetizioni del Test 4 (rate crescenti)
├── run_test5_reps.sh      ripetizioni del Test 5 (single e load, con warm-up e attesa del riposo)
├── results/
│   ├── raw/               dati grezzi (una riga per run). Non vanno modificati
│   ├── tables/            tabelle riassuntive (media, dev. std, mediana) generate da analysis/
│   └── figures/           grafici PNG generati da analysis/
└── analysis/              script Python per tabelle e grafici (vedi analysis/README.md)
```

## Come eseguire

### Prerequisiti
Docker Desktop, [k6](https://k6.io) (`brew install k6`), Python 3. I `.sh` sono compatibili con
la bash 3.2 di macOS.

### 1. Avviare database e backend
```bash
docker compose up -d --build
```
Lo schema e i dati (10.000 item e le altre tabelle) vengono creati da `infra/postgres/`.
Per ripartire con un database pulito: `docker compose down -v`.

### 2. Lanciare i test
Ripetizioni complete di un test:
```bash
./run_test1_reps.sh                                   # Test 1, 10 ripetizioni per linguaggio
./run_test4_reps.sh                                   # Test 4
TESTS=quote PHASES=load LANGS=rust caffeinate -dims ./run_test5_reps.sh   # Test 5 (esempio)
```
Gli script del Test 5 si controllano con variabili d'ambiente: `TESTS` (`quote`, `fannkuch`),
`PHASES` (`single`, `load`), `LANGS`, `REPS`, `QUOTE_RATES`, `FANNKUCH_RATES`. Nel load, se tutti i
run di un rate hanno più del 50% di richieste fallite, i rate successivi vengono saltati.

Un singolo run (usato anche dai Test 2 e 3):
```bash
python3 run_benchmark.py --language rust --container tesi-benchmark-rust-bench-1 --port 3000 \
    --vus 20 --test test2_heavy_query
python3 run_benchmark.py ... --rate 400 --test test5a_quote_load --script test5_compute/k6.quote.js --k6-env N=100000
```
`--vus` è per i test a modello chiuso (1-3), `--rate` per quelli a modello aperto (4 e 5-load).

**Durante i run:** non interrompere con Ctrl-C (un run saturo dura circa 40 s ma finisce da solo),
non usare il Mac per altro e tenerlo collegato alla corrente.

### 3. Tabelle e grafici
```bash
python3 -m venv analysis/.venv && analysis/.venv/bin/pip install -r analysis/requirements.txt
analysis/.venv/bin/python analysis/make_tables.py    # -> results/tables/
analysis/.venv/bin/python analysis/make_figures.py   # -> results/figures/
```

## Formato dei dati (`results/raw/*.csv`)
Una riga per run. Colonne principali: `language`, `run_id` (ripetizione 1-5 dentro ogni
linguaggio e rate), `avg_ms`, `p90_ms`, `p95_ms`, `p99_ms`, `req_per_s` (richieste servite),
`checks_pct` (risposte corrette), `cpu_avg_pct`, `mem_avg_mib` (backend), `db_cpu_avg_pct`,
`target_rate` (rate imposto, solo nei test a modello aperto), `dropped_iterations`,
`failed_pct`, `vus` (picco di VU usati da k6: è un risultato, non un parametro), `k6_env`.
I file del Test 5 sono organizzati a gruppi (rust, java, node dello stesso run, righe vuote tra i
gruppi); i parser CSV ignorano le righe vuote.

## Note metodologiche e limiti
- **k6 e i container girano sulla stessa macchina** (MacBook Pro, Apple M1, 16 GB, macOS), non dedicata:
  a saturazione anche k6 consuma CPU. Il motore Docker usa una VM, che aggiunge overhead.
- **Java nel Test 5** usa `-XX:MaxRAMPercentage=75` (heap di 384 MB): con l'heap di default (128 MB)
  andava in `OutOfMemoryError` sotto carico. I dati con l'heap di default sono conservati in
  `results/raw/test5a_quote_load_java_default_heap.csv`. I Test 1-4 usano l'heap di default.
- **Saturazione**: un rate è considerato saturo se la latenza media supera di 10 volte quella del
  rate più basso, oppure se almeno l'1% delle richieste fallisce (stesso criterio per tutti).
  Vicino alla saturazione alcuni livelli sono instabili (run molto diversi tra loro): vedi le
  barre min-max nelle figure.
- Ogni serie di run è preceduta da un warm-up non registrato (Test 5) e da un'attesa del ritorno a
  riposo tra un run e l'altro.
- Il Test 2 a 999 VU ha solo 2 run per linguaggio: non significativo (il DB è il collo di bottiglia).
