import http from 'k6/http';
import { check } from 'k6';

// Test 5a (calcolo puro): preventivo di noleggio su N righe, senza DB né attese.
// Due modalità, scelte da run_benchmark.py:
//  - fase A, costo della singola richiesta: senza RATE, modello chiuso con --vus 1 e nessuna
//    pausa tra le richieste → la latenza coincide con il tempo di calcolo;
//  - fase B, throughput sotto carico: con RATE, modello aperto (constant-arrival-rate) come
//    nel Test 4 → si cerca il livello a cui ciascun backend satura.
// Ogni risposta viene confrontata con il checksum atteso: i tre backend devono fare
// esattamente lo stesso calcolo.
const N = Number(__ENV.N || 1000000);
const RATE = __ENV.RATE ? Number(__ENV.RATE) : null;
const DURATION = __ENV.DURATION || '30s';

// valori di riferimento (identici in Rust, Java e Node)
const EXPECTED_CHECKSUM = {
  1000: 230245810,
  100000: 816530588,
  1000000: 131544379,
  2000000: 988998026,
};
if (EXPECTED_CHECKSUM[N] === undefined) {
  throw new Error(`N=${N} non ha un checksum atteso: aggiungerlo a EXPECTED_CHECKSUM`);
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
  const res = http.get(`${BASE_URL}/compute/quote/${N}`, { timeout: '10s' });
  check(res, {
    'status is 200': (r) => r.status === 200,
    'checksum corretto': (r) => r.status === 200 && r.json('checksum') === EXPECTED_CHECKSUM[N],
  });
}
