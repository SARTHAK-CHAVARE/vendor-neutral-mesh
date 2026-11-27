// Measure the canary split under load: counts responses per backend version.
//   scripts/canary.sh 10
//   k6 run -e BASE_URL=http://localhost:8080 load-tests/canary.js
import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';
const servedV1 = new Counter('served_by_v1');
const servedV2 = new Counter('served_by_v2');

export const options = {
  scenarios: {
    sample: {
      executor: 'shared-iterations',
      vus: 10,
      iterations: Number(__ENV.REQUESTS || 500),
      maxDuration: '5m',
    },
  },
};

export default function () {
  const res = http.get(`${BASE_URL}/api/info`);
  const ok = check(res, { 'status is 200': (r) => r.status === 200 });
  if (!ok) {
    return;
  }
  const version = res.json('backend_version');
  if (version === 'v1') servedV1.add(1);
  if (version === 'v2') servedV2.add(1);
}

export function handleSummary(data) {
  const v1 = data.metrics.served_by_v1 ? data.metrics.served_by_v1.values.count : 0;
  const v2 = data.metrics.served_by_v2 ? data.metrics.served_by_v2.values.count : 0;
  const failed = data.metrics.http_req_failed.values.passes;
  const total = v1 + v2;
  const pct = (n) => (total ? ((n * 100) / total).toFixed(1) : '0.0');
  return {
    stdout: `\nbackend v1: ${v1} (${pct(v1)}%)   backend v2: ${v2} (${pct(v2)}%)   failed requests: ${failed}\n`,
  };
}
