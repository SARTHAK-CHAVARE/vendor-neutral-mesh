// Ramp the load up and down to watch the HorizontalPodAutoscaler add pods.
// In a second terminal:   kubectl -n mesh-demo get hpa -w
//   k6 run -e BASE_URL=http://localhost:8080 load-tests/stress-hpa.js
//   k6 run -e PEAK_RATE=300 load-tests/stress-hpa.js
import http from 'k6/http';
import { check } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';
const PEAK = Number(__ENV.PEAK_RATE || 150);   // requests per second at the peak

export const options = {
  scenarios: {
    ramp: {
      executor: 'ramping-arrival-rate',
      startRate: 5,
      timeUnit: '1s',
      preAllocatedVUs: 50,
      maxVUs: Math.max(200, PEAK * 2),
      stages: [
        { target: Math.round(PEAK / 3), duration: '1m' },
        { target: PEAK, duration: '2m' },
        { target: PEAK, duration: '2m' },   // hold the peak while the HPA reacts
        { target: 5, duration: '1m' },
      ],
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.05'],
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const res = http.get(`${BASE_URL}/api/info`);
  check(res, { 'status is 200': (r) => r.status === 200 });
}
