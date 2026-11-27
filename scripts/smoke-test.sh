#!/usr/bin/env bash
# End-to-end smoke test against a running deployment (compose, kind, k3s...).
#   scripts/smoke-test.sh [base-url]        default http://localhost:8080
# Exits non-zero if any check fails.
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require curl

url="${1:-http://localhost:${INGRESS_HOST_PORT}}"
name="smoke-$(date +%s)-$RANDOM"
failures=0

check() {  # check <description> <command...>
  local desc="$1"
  shift
  if "$@"; then
    ok "$desc"
  else
    warn "FAILED: $desc"
    failures=$((failures + 1))
  fi
}

status_of() { curl -s -o /dev/null -m 15 -w '%{http_code}' "$@"; }

# Containers report "started" before the app listens, and the Istio ingress gateway
# needs a moment to receive new routes after a deploy, so wait (bounded) for a first 200.
wait_seconds="${SMOKE_WAIT:-90}"
log "Waiting up to ${wait_seconds}s for ${url}/healthz"
deadline=$((SECONDS + wait_seconds))
until [[ "$(status_of "${url}/healthz")" == "200" ]]; do
  ((SECONDS < deadline)) || die "No HTTP 200 from ${url}/healthz after ${wait_seconds}s"
  sleep 2
done

log "Smoke testing ${url}"
check "home page returns 200" test "$(status_of "${url}/")" = "200"
check "home page lists products" bash -c "curl -s -m 15 '${url}/' | grep -q 'Product A'"
check "/api/info reports a backend version" bash -c "curl -s -m 15 '${url}/api/info' | grep -Eq '\"backend_version\": ?\"v[12]\"'"
check "stylesheet is served" test "$(status_of "${url}/static/style.css")" = "200"
check "adding a product redirects (303)" \
  test "$(status_of -X POST --data-urlencode "name=${name}" --data-urlencode "price=12.50" "${url}/products")" = "303"
check "the new product appears on the page" bash -c "curl -s -m 15 '${url}/' | grep -q '${name}'"
check "invalid price is rejected (400)" \
  test "$(status_of -X POST --data-urlencode "name=bad" --data-urlencode "price=abc" "${url}/products")" = "400"
check "security headers are set" bash -c "curl -s -I -m 15 '${url}/' | grep -qi 'x-content-type-options: nosniff'"

if ((failures > 0)); then
  die "${failures} smoke check(s) failed"
fi
ok "All smoke checks passed"
