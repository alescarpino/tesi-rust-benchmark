import Fastify from 'fastify';
import pg from 'pg';
import { setTimeout as sleep } from 'node:timers/promises';

const { Pool } = pg;

const pool = new Pool({
  connectionString: process.env.DATABASE_URL,
});

const fastify = Fastify();

fastify.get('/items/:id', async (request, reply) => {
  const { id } = request.params;
  const result = await pool.query('SELECT id, name, price FROM items WHERE id = $1', [id]);
  if (result.rows.length === 0) {
    return reply.code(404).send();
  }
  return result.rows[0];
});

fastify.post('/items', async (request, reply) => {
  const { name, price } = request.body;
  const result = await pool.query(
    'INSERT INTO items (name, price) VALUES ($1, $2) RETURNING id, name, price',
    [name, price]
  );
  return result.rows[0];
});

fastify.put('/items/:id', async (request, reply) => {
  const { id } = request.params;
  const { name, price } = request.body;
  await pool.query('UPDATE items SET name = $1, price = $2 WHERE id = $3', [name, price, id]);
  return reply.code(200).send();
});

fastify.delete('/items/:id', async (request, reply) => {
  const { id } = request.params;
  await pool.query('DELETE FROM items WHERE id = $1', [id]);
  return reply.code(204).send();
});

fastify.get('/reports/revenue-by-branch', async (request, reply) => {
  const result = await pool.query(`
    SELECT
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
    LIMIT 50
  `);
  return result.rows;
});

// Test 3 (serializzazione): come in Java, nessuna struct/tipo intermedio è richiesto —
// JavaScript è a tipizzazione dinamica, quindi l'oggetto annidato si costruisce "al volo"
// dentro il map(), senza dover dichiarare prima nessuna forma (a differenza di Rust).
fastify.get('/reports/contract-rows-detailed', async (request, reply) => {
  const result = await pool.query(`
    SELECT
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
    LIMIT 1000
  `);
  return result.rows.map((r) => ({
    contract_id: r.contract_id,
    branch: { id: r.branch_id, name: r.branch_name },
    item: { id: r.item_id, name: r.item_name },
    quantity: r.quantity,
    price: r.price,
    line_number: Number(r.line_number),
  }));
});

// Test 3 (deserializzazione): Fastify/Node deserializza il body JSON automaticamente
// PRIMA di invocare l'handler (equivalente a Json<T> in Axum e @RequestBody in Spring) —
// request.body arriva già come oggetto JS. Nessuna scrittura su DB (costo già isolato
// nel Test 1).
fastify.post('/contract-rows/validate', async (request, reply) => {
  const rows = request.body.rows;
  const received = rows.length;
  const valid = rows.filter(
    (r) => r.item_id > 0 && r.quantity > 0 && Number(r.price) >= 0
  ).length;
  return { received, valid, invalid: received - valid };
});

// Test 4 (concorrenza): simula un'attesa di I/O senza DB né CPU. L'await su un timer non
// blocca l'event loop: la richiesta resta in sospeso e il thread serve le altre.
fastify.get('/concurrency/wait/:ms', async (request, reply) => {
  const ms = Number(request.params.ms);
  await sleep(ms);
  return { waited_ms: ms };
});

// Test 5 (calcolo puro): stessi algoritmi di Rust e Java, riportati riga per riga. Nessuna
// libreria e solo interi: tutti i valori restano sotto 2^53, quindi i number di JavaScript li
// rappresentano esattamente e i checksum dei tre backend devono coincidere.
// Il calcolo gira sull'unico thread dell'event loop, che è il comportamento standard di Node:
// finché una richiesta calcola, tutte le altre restano in attesa.
const MAX_QUOTE_LINES = 2_000_000; // per non sforare i 512 MB del container
const MAX_FANNKUCH_N = 12;

// ---- Test 5a: preventivo di noleggio ----

// generatore "minimal standard" (Park-Miller): stesso seme, stessa sequenza in tutti i linguaggi
function createLcg(seed) {
  let state = seed;
  return () => {
    state = (state * 48271) % 2147483647;
    return state;
  };
}

// sconto a scaglioni sulla durata, più un extra per i noleggi di 3 o più mezzi
function discountPct(days, quantity) {
  let byDays;
  if (days >= 30) {
    byDays = 15;
  } else if (days >= 14) {
    byDays = 10;
  } else if (days >= 7) {
    byDays = 5;
  } else {
    byDays = 0;
  }
  const byQuantity = quantity >= 3 ? 3 : 0;
  return byDays + byQuantity;
}

function computeQuote(n) {
  // 1. "carica" le righe del preventivo, come se arrivassero dal DB
  const next = createLcg(42);
  const lines = new Array(n);
  for (let i = 0; i < n; i++) {
    const dailyRateCents = 5_000 + (next() % 95_001);
    const days = 1 + (next() % 60);
    const quantity = 1 + (next() % 5);
    lines[i] = { dailyRateCents, days, quantity };
  }

  // 2. calcola imponibile, sconto, IVA e totale di ogni riga (arrotondamento al centesimo);
  // Math.floor sostituisce la divisione intera di Rust e Java (i valori sono tutti positivi)
  let totalCents = 0;
  let discountedLines = 0;
  let checksum = 0;
  for (const line of lines) {
    const gross = line.dailyRateCents * line.days * line.quantity;
    const pct = discountPct(line.days, line.quantity);
    if (pct > 0) {
      discountedLines++;
    }
    const discount = Math.floor((gross * pct + 50) / 100);
    const net = gross - discount;
    const vat = Math.floor((net * 22 + 50) / 100);
    const lineTotal = net + vat;

    totalCents += lineTotal;
    checksum = (checksum * 31 + lineTotal) % 1_000_000_007;
  }

  return { lines: n, discounted_lines: discountedLines, total_cents: totalCents, checksum };
}

// ---- Test 5b: fannkuch-redux (versione semplice a singolo thread) ----
// Int32Array è l'equivalente JavaScript degli array di interi a dimensione fissa di Rust e Java

function fannkuch(n) {
  const perm1 = new Int32Array(n); // permutazione corrente
  for (let i = 0; i < n; i++) {
    perm1[i] = i;
  }
  const perm = new Int32Array(n); // copia su cui si fanno i flip
  const count = new Int32Array(n); // contatori per generare la permutazione successiva
  let maxFlips = 0;
  let checksum = 0;
  let permCount = 0;
  let r = n;

  while (true) {
    while (r !== 1) {
      count[r - 1] = r;
      r--;
    }

    // conta i flip della permutazione corrente
    perm.set(perm1);
    let flips = 0;
    let k = perm[0];
    while (k !== 0) {
      let i = 0;
      let j = k;
      while (i < j) {
        const tmp = perm[i];
        perm[i] = perm[j];
        perm[j] = tmp;
        i++;
        j--;
      }
      flips++;
      k = perm[0];
    }
    if (flips > maxFlips) {
      maxFlips = flips;
    }
    checksum += permCount % 2 === 0 ? flips : -flips;

    // genera la permutazione successiva (rotazione dei primi r+1 elementi)
    while (true) {
      if (r === n) {
        return { n, checksum, max_flips: maxFlips };
      }
      const perm0 = perm1[0];
      for (let i = 0; i < r; i++) {
        perm1[i] = perm1[i + 1];
      }
      perm1[r] = perm0;
      count[r]--;
      if (count[r] > 0) {
        break;
      }
      r++;
    }
    permCount++;
  }
}

fastify.get('/compute/quote/:n', async (request, reply) => {
  const n = Number(request.params.n);
  if (!Number.isInteger(n) || n < 0 || n > MAX_QUOTE_LINES) {
    return reply.code(400).send();
  }
  return computeQuote(n);
});

fastify.get('/compute/fannkuch/:n', async (request, reply) => {
  const n = Number(request.params.n);
  if (!Number.isInteger(n) || n < 1 || n > MAX_FANNKUCH_N) {
    return reply.code(400).send();
  }
  return fannkuch(n);
});

fastify.listen({ port: 8080, host: '0.0.0.0' }, (err) => {
  if (err) {
    console.error(err);
    process.exit(1);
  }
});
