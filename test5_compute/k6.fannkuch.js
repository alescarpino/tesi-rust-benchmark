import http from 'k6/http';
import { check } from 'k6';

// Test 5b (calcolo puro): fannkuch-redux del Computer Language Benchmarks Game, lo stesso
// problema usato da Pereira et al. (2017). Stesse due modalità di k6.quote.js:
//  - fase A (senza RATE): modello chiuso con --vus 1, costo della singola richiesta;
//  - fase B (con RATE): modello aperto, throughput sotto carico.
// Checksum e numero massimo di flip vengono confrontati con i valori di riferimento noti.
const N = Number(__ENV.N || 10);
const RATE = __ENV.RATE ? Number(__ENV.RATE) : null;
const DURATION = __ENV.DURATION || '30s';

// valori di riferimento del Benchmarks Game (identici in Rust, Java e Node)
const EXPECTED = {
  7: { checksum: 228, max_flips: 16 },
  8: { checksum: 1616, max_flips: 22 },
  9: { checksum: 8629, max_flips: 30 },
  10: { checksum: 73196, max_flips: 38 },
  11: { checksum: 556355, max_flips: 51 },
  12: { checksum: 3968050, max_flips: 65 },
};
if (EXPECTED[N] === undefined) {
  throw new Error(`N=${N} non ha un risultato atteso: aggiungerlo a EXPECTED`);
}

const summaryTrendStats = ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'];

export const options = RATE
  ? {
      scenarios: {
        open_model: {
          executor: 'constant-arrival-rate',
          rate: RATE,
          timeUnit: '1s',
          duration: DURATION,
          preAllocatedVUs: Math.max(10, RATE),
          // un backend saturo accumula richieste in coda fino al timeout: servono VU di riserva
          maxVUs: Math.max(100, RATE * 10),
        },
      },
      summaryTrendStats,
    }
  : { vus: 1, duration: DURATION, summaryTrendStats };

const BASE_URL = __ENV.BASE_URL || 'http://localhost:3000';

export default function () {
  const res = http.get(`${BASE_URL}/compute/fannkuch/${N}`, { timeout: '10s' });
  check(res, {
    'status is 200': (r) => r.status === 200,
    'risultato corretto': (r) =>
      r.status === 200 &&
      r.json('checksum') === EXPECTED[N].checksum &&
      r.json('max_flips') === EXPECTED[N].max_flips,
  });
}
