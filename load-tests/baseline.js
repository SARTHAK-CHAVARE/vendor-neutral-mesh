// Baseline load test: a steady request rate, used to record latency and error
// rate before any change (the "baseline" for capacity planning).
//   k6 run -e BASE_URL=http://localhost:8080 load-tests/baseline.js
//   k6 run -e RATE=50 -e DURATION=2m load-tests/baseline.js
import http from 'k6/http';
import { check } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';
const RATE = Number(__ENV.RATE || 20);          // requests per second
const DURATION = __ENV.DURATION || '1m';

export const options = {
  scenarios: {
    steady: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: Math.max(10, RATE),
      maxVUs: Math.max(50, RATE * 4),
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],          // under 1% errors
    http_req_duration: ['p(95)<500'],        // 95% of requests under 500 ms
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  // Each request goes frontend -> backend -> database.
  const res = http.get(`${BASE_URL}/api/info`, { tags: { endpoint: 'api_info' } });
  check(res, {
    'status is 200': (r) => r.status === 200,
    'has backend version': (r) => r.status === 200 && r.json('backend_version') !== null,
  });
}

export function handleSummary(data) {
  const out = __ENV.SUMMARY_FILE;
  const result = { stdout: textSummary(data) };
  if (out) {
    result[out] = JSON.stringify(data, null, 2);
  }
  return result;
}

function textSummary(data) {
  const d = data.metrics.http_req_duration.values;
  const failed = data.metrics.http_req_failed.values.rate;
  const reqs = data.metrics.http_reqs.values;
  return [
    '',
    `requests: ${reqs.count} (${reqs.rate.toFixed(1)}/s)   errors: ${(failed * 100).toFixed(2)}%`,
    `latency ms: avg ${d.avg.toFixed(1)}  p50 ${d.med.toFixed(1)}  p90 ${d['p(90)'].toFixed(1)}  ` +
      `p95 ${d['p(95)'].toFixed(1)}  p99 ${d['p(99)'].toFixed(1)}  max ${d.max.toFixed(1)}`,
    '',
  ].join('\n');
}
