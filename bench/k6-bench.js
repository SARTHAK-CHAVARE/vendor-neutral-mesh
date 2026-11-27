// Load script used inside the cluster by bench/run-benchmark.sh.
// Prints one line "BENCH_RESULT {...}" that the runner parses.
import http from 'k6/http';
import { check } from 'k6';

const TARGET = __ENV.TARGET || 'http://frontend:8080/api/info';
const RATE = Number(__ENV.RATE || 50);
const DURATION = __ENV.DURATION || '60s';
const WARMUP = __ENV.WARMUP || '15s';

export const options = {
  scenarios: {
    // Warm-up traffic is tagged and excluded from the measured numbers.
    warmup: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: WARMUP,
      preAllocatedVUs: Math.max(10, RATE),
      maxVUs: RATE * 4,
      tags: { phase: 'warmup' },
    },
    measure: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      startTime: WARMUP,
      preAllocatedVUs: Math.max(10, RATE),
      maxVUs: RATE * 4,
      tags: { phase: 'measure' },
    },
  },
  // Sub-metrics for the measured phase only.
  thresholds: {
    'http_req_duration{phase:measure}': ['max>=0'],
    'http_req_failed{phase:measure}': ['rate>=0'],
    'http_reqs{phase:measure}': ['count>=0'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const res = http.get(TARGET);
  check(res, { 'status is 200': (r) => r.status === 200 });
}

export function handleSummary(data) {
  const d = data.metrics['http_req_duration{phase:measure}'].values;
  const failed = data.metrics['http_req_failed{phase:measure}'].values;
  const reqs = data.metrics['http_reqs{phase:measure}'].values;
  const result = {
    target_rps: RATE,
    duration: DURATION,
    requests: reqs.count,
    error_rate: failed.rate,
    latency_ms: {
      avg: d.avg,
      p50: d.med,
      p90: d['p(90)'],
      p95: d['p(95)'],
      p99: d['p(99)'],
      max: d.max,
    },
  };
  return { stdout: `BENCH_RESULT ${JSON.stringify(result)}\n` };
}
