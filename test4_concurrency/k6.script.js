import http from 'k6/http';
import { check } from 'k6';

// Test 4 (concorrenza): modello di carico APERTO. k6 invia RATE richieste/s fisse,
// indipendentemente da quanto risponde il server (a differenza dei Test 1-3, dove ogni VU
// aspetta la risposta prima di ripartire). Se il backend non regge, la latenza cresce e
// compaiono errori o dropped_iterations invece di rallentare il carico.
// L'endpoint attende WAIT_MS senza DB né CPU: misura solo il modello di concorrenza.
const RATE = Number(__ENV.RATE || 1000);
const WAIT_MS = Number(__ENV.WAIT_MS || 100);

export const options = {
  scenarios: {
    open_model: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: '30s',
      // legge di Little: richieste in volo = RATE * WAIT_MS/1000; i VU servono con margine
      preAllocatedVUs: Math.ceil(RATE * (WAIT_MS / 1000) * 2),
      maxVUs: Math.ceil(RATE * (WAIT_MS / 1000) * 10),
    },
  },
  summaryTrendStats: ['avg', 'min', 'med', 'max', 'p(90)', 'p(95)', 'p(99)'],
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:3000';

export default function () {
  const res = http.get(`${BASE_URL}/concurrency/wait/${WAIT_MS}`, { timeout: '10s' });
  check(res, { 'status is 200': (r) => r.status === 200 });
}
