#!/usr/bin/env bash
# End-to-end test of the service-mesh features on a running cluster
# (run after scripts/up.sh). Also used by the CI workflow on GitHub Actions.
#   1. smoke test through the Istio ingress gateway
#   2. every pod has an Envoy sidecar
#   3. canary weights are honoured (0%, 100%, 50%)
#   4. mTLS is STRICT: a client outside the mesh cannot reach the backend
#   5. AuthorizationPolicy: frontend may not call the database directly; backend may
#   6. retries hide most failures of a bad canary
# Leaves the routing at 100% v1 and backend-v2 healthy when it finishes.
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require kubectl curl
dir="$(dirname "$0")"
url="${1:-http://localhost:${INGRESS_HOST_PORT}}"
failures=0

pass() { ok "PASS: $*"; }
fail() { warn "FAIL: $*"; failures=$((failures + 1)); }

split_counts() {  # split_counts <n> -> prints "v1 v2 errors"
  local n="$1" v1=0 v2=0 errors=0 body code
  for ((i = 0; i < n; i++)); do
    body="$(curl -s -m 10 -w '\n%{http_code}' "${url}/api/info" || true)"
    code="${body##*$'\n'}"
    if [[ "$code" != "200" ]]; then
      errors=$((errors + 1))
    elif [[ "$body" == *'"backend_version":"v2"'* ]]; then
      v2=$((v2 + 1))
    else
      v1=$((v1 + 1))
    fi
  done
  echo "$v1 $v2 $errors"
}

restore() {
  "${dir}/canary.sh" fix >/dev/null 2>&1 || true
  "${dir}/canary.sh" rollback >/dev/null 2>&1 || true
  kubectl delete pod mtls-probe -n default --ignore-not-found >/dev/null 2>&1 || true
}
trap restore EXIT

log "1. Smoke test through the ingress gateway"
if "${dir}/smoke-test.sh" "$url"; then pass "smoke test"; else fail "smoke test"; fi

log "2. Sidecar injection"
pods_without_proxy="$(kubectl -n "$NAMESPACE" get pods -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.containers[*].name}{" "}{.spec.initContainers[*].name}{"\n"}{end}' | grep -cv istio-proxy || true)"
if [[ "$pods_without_proxy" == "0" ]]; then pass "all pods have istio-proxy"; else fail "${pods_without_proxy} pod(s) without istio-proxy"; fi

log "3. Canary weights"
"${dir}/canary.sh" 0 >/dev/null
sleep 5  # give Envoy a moment to receive the new routes
read -r v1 v2 errors < <(split_counts 50)
if ((v2 == 0 && errors == 0)); then pass "0% -> v1=${v1} v2=${v2}"; else fail "0% -> v1=${v1} v2=${v2} errors=${errors}"; fi
"${dir}/canary.sh" 100 >/dev/null
sleep 5
read -r v1 v2 errors < <(split_counts 50)
if ((v1 == 0 && errors == 0)); then pass "100% -> v1=${v1} v2=${v2}"; else fail "100% -> v1=${v1} v2=${v2} errors=${errors}"; fi
"${dir}/canary.sh" 50 >/dev/null
sleep 5
read -r v1 v2 errors < <(split_counts 200)
# With 200 requests a fair 50/50 split lands between 70 and 130 more than 99.9% of the time.
if ((v2 >= 70 && v2 <= 130 && errors == 0)); then pass "50% -> v1=${v1} v2=${v2}"; else fail "50% -> v1=${v1} v2=${v2} errors=${errors}"; fi

log "4. Strict mTLS: a pod outside the mesh must not reach the backend"
# The probe runs in the "default" namespace (no sidecar) and sends plain HTTP.
# STRICT mTLS should drop the connection before any HTTP answer (not even a 403).
probe_image="$(kubectl -n "$NAMESPACE" get deploy backend-v1 -o jsonpath='{.spec.template.spec.containers[0].image}')"
mtls_probe="import urllib.request, urllib.error
try:
    print('HTTP', urllib.request.urlopen('http://backend.${NAMESPACE}:8080/api/products', timeout=5).status)
except urllib.error.HTTPError as e:
    print('HTTP', e.code)
except Exception as e:
    print('CONN', type(e).__name__)"
kubectl delete pod mtls-probe -n default --ignore-not-found >/dev/null
kubectl run mtls-probe -n default --image="$probe_image" --image-pull-policy=IfNotPresent --restart=Never \
  --command -- python3 -c "$mtls_probe" >/dev/null
kubectl wait pod/mtls-probe -n default --for=jsonpath='{.status.phase}'=Succeeded --timeout=120s >/dev/null || true
outcome="$(kubectl logs mtls-probe -n default 2>/dev/null || true)"
if [[ "$outcome" == CONN* ]]; then pass "plain-text request was refused (${outcome})"; else fail "plain-text request got '${outcome}'"; fi

log "5. AuthorizationPolicy"
probe='import sys, urllib.request, urllib.error
try:
    print(urllib.request.urlopen("http://database:8080/products", timeout=5).status)
except urllib.error.HTTPError as e:
    print(e.code)'
from_frontend="$(kubectl -n "$NAMESPACE" exec deploy/frontend -c frontend -- python3 -c "$probe" 2>/dev/null || true)"
from_backend="$(kubectl -n "$NAMESPACE" exec deploy/backend-v1 -c backend -- python3 -c "$probe" 2>/dev/null || true)"
if [[ "$from_frontend" == "403" ]]; then pass "frontend -> database denied (403)"; else fail "frontend -> database returned '${from_frontend}'"; fi
if [[ "$from_backend" == "200" ]]; then pass "backend -> database allowed (200)"; else fail "backend -> database returned '${from_backend}'"; fi

log "6. Retries during a bad canary (v2 fails 50% of requests, 50% of traffic to v2)"
"${dir}/canary.sh" break 0.5 >/dev/null
"${dir}/canary.sh" 50 >/dev/null
sleep 5
read -r v1 v2 errors < <(split_counts 200)
# Without retries about 25% of requests would fail; with 3 retries about 3% should.
if ((errors <= 30)); then pass "errors=${errors}/200 (v1=${v1} v2=${v2})"; else fail "errors=${errors}/200 is too high"; fi

if ((failures > 0)); then
  die "${failures} mesh check(s) failed"
fi
ok "All mesh checks passed"
