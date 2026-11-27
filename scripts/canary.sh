#!/usr/bin/env bash
# Canary release controls for backend v2.
#   scripts/canary.sh 10          send 10% of backend traffic to v2 (0-100)
#   scripts/canary.sh status      show the current split
#   scripts/canary.sh break 0.3   make v2 fail 30% of its requests (simulated bad release)
#   scripts/canary.sh fix         stop the simulated failures
#   scripts/canary.sh rollback    send everything back to v1
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require kubectl

vs_weights() {
  kubectl -n "$NAMESPACE" get virtualservice backend \
    -o jsonpath='{range .spec.http[*]}{.name}{": v1="}{.route[0].weight}{"% v2="}{.route[1].weight}{"%\n"}{end}'
}

set_weight() {
  local v2="$1" v1
  if ! [[ "$v2" =~ ^[0-9]+$ ]] || ((v2 > 100)); then
    die "Weight must be a whole number from 0 to 100"
  fi
  v1=$((100 - v2))
  # The "test" operations make the patch fail safely if the VirtualService
  # layout ever changes (route 0 must be v1, route 1 must be v2).
  local patch
  patch=$(cat <<EOF
[
  {"op": "test", "path": "/spec/http/0/name", "value": "reads"},
  {"op": "test", "path": "/spec/http/1/name", "value": "writes"},
  {"op": "test", "path": "/spec/http/0/route/0/destination/subset", "value": "v1"},
  {"op": "test", "path": "/spec/http/0/route/1/destination/subset", "value": "v2"},
  {"op": "test", "path": "/spec/http/1/route/0/destination/subset", "value": "v1"},
  {"op": "test", "path": "/spec/http/1/route/1/destination/subset", "value": "v2"},
  {"op": "replace", "path": "/spec/http/0/route/0/weight", "value": ${v1}},
  {"op": "replace", "path": "/spec/http/0/route/1/weight", "value": ${v2}},
  {"op": "replace", "path": "/spec/http/1/route/0/weight", "value": ${v1}},
  {"op": "replace", "path": "/spec/http/1/route/1/weight", "value": ${v2}}
]
EOF
)
  kubectl -n "$NAMESPACE" patch virtualservice backend --type=json -p "$patch" >/dev/null
  ok "Backend traffic is now v1=${v1}% v2=${v2}%"
  vs_weights
}

case "${1:-status}" in
  status) vs_weights ;;
  rollback) set_weight 0 ;;
  break)
    rate="${2:-0.3}"
    log "Making backend-v2 fail ${rate} of API requests (FAILURE_RATE=${rate})"
    kubectl -n "$NAMESPACE" set env deploy/backend-v2 "FAILURE_RATE=${rate}"
    kubectl -n "$NAMESPACE" rollout status deploy/backend-v2 --timeout=180s
    ;;
  fix)
    kubectl -n "$NAMESPACE" set env deploy/backend-v2 FAILURE_RATE=0
    kubectl -n "$NAMESPACE" rollout status deploy/backend-v2 --timeout=180s
    ok "backend-v2 is healthy again"
    ;;
  *) set_weight "$1" ;;
esac
