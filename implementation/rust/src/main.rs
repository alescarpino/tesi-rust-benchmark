use axum::{extract::{Path, State}, routing::{get, post, delete, put}, Json, Router, http::StatusCode};
use serde::{Serialize, Deserialize};
use sqlx::{postgres::PgPoolOptions, FromRow, PgPool};

#[derive(Deserialize)]
#[derive(Serialize, FromRow)]
struct Item { id: i32, name: String, price: rust_decimal::Decimal }

#[derive(Serialize, FromRow)]
#[derive(Deserialize)]
struct ItemPayLoad { name: String, price: rust_decimal::Decimal }


//TEST 1 CRUD //
async fn get_item(State(pool): State<PgPool>, Path(id): Path<i32>) -> Result<Json<Item>, StatusCode> {
    sqlx::query_as::<_,Item>("SELECT id, name, price FROM items where id = $1")
        .bind(id)
        .fetch_one(&pool)
        .await
        .map(Json)
        .map_err(|_| StatusCode::NOT_FOUND)
}
async fn create_item(State(pool): State<PgPool>,Json(item):Json<ItemPayLoad>) -> Result<Json<Item>,StatusCode>{
    sqlx::query_as::<_,Item>("INSERT into items(name, price) VALUES ($1,$2) RETURNING id, name, price")
        .bind(&item.name)
        .bind(item.price)
        .fetch_one(&pool)
        .await
        .map(Json)
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)


}

async fn update_item(State(pool): State<PgPool>,Path(id):Path<i32>, Json(item):Json<Item>) -> Result<StatusCode,StatusCode>{
    sqlx::query("UPDATE items SET name = $1, price = $2 WHERE id = $3")
        .bind(&item.name)
        .bind(item.price)
        .bind(id)
        .execute(&pool)
        .await
        .map(|_| StatusCode::CREATED)
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)


}
async fn delete_item(State(pool): State<PgPool>,Path(id): Path<i32>) -> Result<StatusCode,StatusCode>{
    sqlx::query("DELETE FROM items WHERE id = $1")
        .bind(id)
        .execute(&pool)
        .await
        .map(|_| StatusCode::CREATED)
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)


}

// TEST 2 QUERY PESANTE//
#[derive(Serialize, FromRow)]
struct BranchItemRevenue {
    branch_name: String,
    item_name: String,
    total_revenue: rust_decimal::Decimal,
    line_count: i64,
}

async fn revenue_by_branch(
    State(pool): State<PgPool>,
) -> Result<Json<Vec<BranchItemRevenue>>, StatusCode> {
    sqlx::query_as::<_, BranchItemRevenue>(
        "SELECT
            b.name AS branch_name,
            i.name AS item_name,
            SUM(cr.quantity * cr.price) AS total_revenue,
            COUNT(*) AS line_count
        FROM contract_rows cr
        JOIN contracts c ON cr.contract_id = c.id
        JOIN branches b ON c.branch_id = b.id
        JOIN items i ON cr.item_id = i.id
        WHERE c.status IN ('approved', 'ongoing')
          AND c.start_date BETWEEN '2025-01-01' AND '2025-12-31'
        GROUP BY b.name, i.name
        ORDER BY total_revenue DESC
        LIMIT 50",
    )
    .fetch_all(&pool)
    .await
    .map(Json)
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)
}

// TEST 3 SERIALIZZAZIONE E DESERIALIZZAZIONE JSON
// GET  /reports/contract-rows-detailed  
// POST /contract-rows/validate 
#[derive(FromRow)]
struct ContractRowFlat {
    contract_id: i32,
    branch_id: i32,
    branch_name: String,
    item_id: i32,
    item_name: String,
    quantity: i32,
    price: rust_decimal::Decimal,
    line_number: i64,
}

#[derive(Serialize)]
struct BranchRef {
    id: i32,
    name: String,
}

#[derive(Serialize)]
struct ItemRef {
    id: i32,
    name: String,
}

#[derive(Serialize)]
struct ContractRowDetailed {
    contract_id: i32,
    branch: BranchRef,
    item: ItemRef,
    quantity: i32,
    price: rust_decimal::Decimal,
    line_number: i64,
}

async fn contract_rows_detailed(
    State(pool): State<PgPool>,
) -> Result<Json<Vec<ContractRowDetailed>>, StatusCode> {
    let flat_rows = sqlx::query_as::<_, ContractRowFlat>(
        "SELECT
            cr.contract_id,
            b.id AS branch_id,
            b.name AS branch_name,
            i.id AS item_id,
            i.name AS item_name,
            cr.quantity,
            cr.price,
            ROW_NUMBER() OVER (ORDER BY cr.id) AS line_number
        FROM contract_rows cr
        JOIN contracts c ON cr.contract_id = c.id
        JOIN branches b ON c.branch_id = b.id
        JOIN items i ON cr.item_id = i.id
        ORDER BY cr.id
        LIMIT 1000",
    )
    .fetch_all(&pool)
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;

    let detailed: Vec<ContractRowDetailed> = flat_rows
        .into_iter()
        .map(|r| ContractRowDetailed {
            contract_id: r.contract_id,
            branch: BranchRef { id: r.branch_id, name: r.branch_name },
            item: ItemRef { id: r.item_id, name: r.item_name },
            quantity: r.quantity,
            price: r.price,
            line_number: r.line_number,
        })
        .collect();

    Ok(Json(detailed))
}

#[derive(Deserialize)]
struct ContractRowInput {
    item_id: i32,
    quantity: i32,
    price: rust_decimal::Decimal,
}

#[derive(Deserialize)]
struct ValidateRowsPayload {
    rows: Vec<ContractRowInput>,
}

#[derive(Serialize)]
struct ValidateRowsResponse {
    received: usize,
    valid: usize,
    invalid: usize,
}

async fn validate_contract_rows(
    Json(payload): Json<ValidateRowsPayload>,
) -> Json<ValidateRowsResponse> {
    let received = payload.rows.len();
    let valid = payload
        .rows
        .iter()
        .filter(|r| r.item_id > 0 && r.quantity > 0 && r.price >= rust_decimal::Decimal::ZERO)
        .count();

    Json(ValidateRowsResponse {
        received,
        valid,
        invalid: received - valid,
    })
}

// TEST 4 CONCORRENZA //
// Simula un'attesa di I/O (es. chiamata a un servizio esterno) senza DB e senza CPU:
// il task viene sospeso dal runtime Tokio e il thread resta libero per altre richieste.
#[derive(Serialize)]
struct Waited {
    waited_ms: u64,
}

async fn simulated_io(Path(ms): Path<u64>) -> Json<Waited> {
    tokio::time::sleep(std::time::Duration::from_millis(ms)).await;
    Json(Waited { waited_ms: ms })
}

// TEST 5A CALCOLO PURO: PREVENTIVO DI NOLEGGIO //
// Calcolo in stile ARMS su n righe generate in modo deterministico, senza DB né attese.
// Solo interi (importi in centesimi) e nessuna libreria: lo stesso algoritmo, riga per riga,
// va riscritto identico in Java e Node, e il checksum permette di verificare che i tre
// backend facciano esattamente lo stesso lavoro. Tutti i valori restano sotto 2^53, così
// anche i number di JavaScript li rappresentano senza perdita di precisione.
const MAX_QUOTE_LINES: u32 = 2_000_000; // limite per non sforare i 512 MB del container

// generatore pseudo-casuale "minimal standard" (Park-Miller): stesso seme, stessa sequenza
// in tutti e tre i linguaggi; il prodotto massimo (~1e14) sta sotto 2^53
struct Lcg {
    state: i64,
}

impl Lcg {
    fn next(&mut self) -> i64 {
        self.state = self.state * 48271 % 2147483647;
        self.state
    }
}

struct RentalLine {
    daily_rate_cents: i64, // tariffa giornaliera: da 50 a 1000 euro
    days: i64,             // giorni di noleggio: da 1 a 60
    quantity: i64,         // mezzi noleggiati: da 1 a 5
}

#[derive(Serialize)]
struct Quote {
    lines: u32,
    discounted_lines: u32,
    total_cents: i64,
    checksum: i64,
}

// sconto a scaglioni sulla durata, più un extra per i noleggi di 3 o più mezzi
fn discount_pct(days: i64, quantity: i64) -> i64 {
    let by_days = if days >= 30 {
        15
    } else if days >= 14 {
        10
    } else if days >= 7 {
        5
    } else {
        0
    };
    let by_quantity = if quantity >= 3 { 3 } else { 0 };
    by_days + by_quantity
}

fn compute_quote(n: u32) -> Quote {
    // 1. "carica" le righe del preventivo, come se arrivassero dal DB
    let mut rng = Lcg { state: 42 };
    let mut lines = Vec::with_capacity(n as usize);
    for _ in 0..n {
        let daily_rate_cents = 5_000 + rng.next() % 95_001;
        let days = 1 + rng.next() % 60;
        let quantity = 1 + rng.next() % 5;
        lines.push(RentalLine { daily_rate_cents, days, quantity });
    }

    // 2. calcola imponibile, sconto, IVA e totale di ogni riga (arrotondamento al centesimo)
    let mut total_cents = 0;
    let mut discounted_lines = 0;
    let mut checksum = 0;
    for line in &lines {
        let gross = line.daily_rate_cents * line.days * line.quantity;
        let pct = discount_pct(line.days, line.quantity);
        if pct > 0 {
            discounted_lines += 1;
        }
        let discount = (gross * pct + 50) / 100;
        let net = gross - discount;
        let vat = (net * 22 + 50) / 100;
        let line_total = net + vat;

        total_cents += line_total;
        checksum = (checksum * 31 + line_total) % 1_000_000_007;
    }

    Quote { lines: n, discounted_lines, total_cents, checksum }
}

// il calcolo è CPU-bound: eseguito direttamente nell'handler async bloccherebbe il thread
// di Tokio (e con lui tutte le altre richieste); spawn_blocking lo sposta sul pool di thread
// dedicato al lavoro bloccante e lascia il runtime libero di accettare connessioni
async fn rental_quote(Path(n): Path<u32>) -> Result<Json<Quote>, StatusCode> {
    if n > MAX_QUOTE_LINES {
        return Err(StatusCode::BAD_REQUEST);
    }
    tokio::task::spawn_blocking(move || compute_quote(n))
        .await
        .map(Json)
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)
}

// TEST 5B CALCOLO PURO: FANNKUCH-REDUX //
// Problema del Computer Language Benchmarks Game, usato anche da Pereira et al. (2017).
// Per ogni permutazione di 0..n: si legge il primo elemento k, si capovolgono i primi k+1
// elementi e si ripete finché in testa non c'è 0, contando i "flip". Si restituiscono il
// massimo dei flip e un checksum (flip sommati con segno alterno nell'ordine di generazione).
// Versione semplice a singolo thread, scritta con cicli espliciti per poterla riportare
// identica in Java e Node: il confronto è sullo stesso algoritmo, non sulla versione più
// ottimizzata di ciascun linguaggio.
const MAX_FANNKUCH_N: usize = 12; // n! permutazioni: a 12 sono già ~479 milioni

#[derive(Serialize)]
struct FannkuchResult {
    n: usize,
    checksum: i64,
    max_flips: i64,
}

fn fannkuch(n: usize) -> FannkuchResult {
    let mut perm1: Vec<usize> = (0..n).collect(); // permutazione corrente
    let mut perm = vec![0; n]; // copia su cui si fanno i flip
    let mut count = vec![0; n]; // contatori per generare la permutazione successiva
    let mut max_flips = 0;
    let mut checksum = 0;
    let mut perm_count = 0;
    let mut r = n;

    loop {
        while r != 1 {
            count[r - 1] = r;
            r -= 1;
        }

        // conta i flip della permutazione corrente
        perm.copy_from_slice(&perm1);
        let mut flips = 0;
        let mut k = perm[0];
        while k != 0 {
            let mut i = 0;
            let mut j = k;
            while i < j {
                perm.swap(i, j);
                i += 1;
                j -= 1;
            }
            flips += 1;
            k = perm[0];
        }
        if flips > max_flips {
            max_flips = flips;
        }
        checksum += if perm_count % 2 == 0 { flips } else { -flips };

        // genera la permutazione successiva (rotazione dei primi r+1 elementi)
        loop {
            if r == n {
                return FannkuchResult { n, checksum, max_flips };
            }
            let perm0 = perm1[0];
            for i in 0..r {
                perm1[i] = perm1[i + 1];
            }
            perm1[r] = perm0;
            count[r] -= 1;
            if count[r] > 0 {
                break;
            }
            r += 1;
        }
        perm_count += 1;
    }
}

// stesso motivo del Test 5a: calcolo CPU-bound, quindi fuori dal runtime async
async fn fannkuch_redux(Path(n): Path<usize>) -> Result<Json<FannkuchResult>, StatusCode> {
    if n == 0 || n > MAX_FANNKUCH_N {
        return Err(StatusCode::BAD_REQUEST);
    }
    tokio::task::spawn_blocking(move || fannkuch(n))
        .await
        .map(Json)
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)
}

#[tokio::main]
async fn main() {
    let database_url = std::env::var("DATABASE_URL")
        .unwrap_or_else(|_| "postgres://bench:bench@localhost:5432/bench".to_string());

    let pool = PgPoolOptions::new()
        .connect(&database_url)
        .await
        .unwrap();

    let app = Router::new().route("/items/{id}", get(get_item))
                           .route("/items", post(create_item))
                           .route("/items/{id}", put(update_item))
                           .route("/items/{id}", delete(delete_item))
                           .route("/reports/revenue-by-branch", get(revenue_by_branch))
                           .route("/reports/contract-rows-detailed", get(contract_rows_detailed))
                           .route("/contract-rows/validate", post(validate_contract_rows))
                           .route("/concurrency/wait/{ms}", get(simulated_io))
                           .route("/compute/quote/{n}", get(rental_quote))
                           .route("/compute/fannkuch/{n}", get(fannkuch_redux))
                           .with_state(pool);
    let listener = tokio::net::TcpListener::bind("0.0.0.0:3000").await.unwrap();
    axum::serve(listener, app).await.unwrap();
}

