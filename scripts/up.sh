#!/usr/bin/env bash
# One command from nothing to a running, tested demo:
# cluster -> images -> Istio -> observability -> app -> smoke test.
#   SKIP_ADDONS=1 scripts/up.sh    skip Prometheus/Grafana/Jaeger/Kiali (saves ~1 GB RAM)
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
dir="$(dirname "$0")"

"${dir}/cluster-up.sh"
"${dir}/build-images.sh"
"${dir}/load-images.sh"
"${dir}/install-istio.sh"
if [[ "${SKIP_ADDONS:-0}" != "1" ]]; then
  "${dir}/install-addons.sh"
fi
MESH=istio "${dir}/deploy.sh"

if [[ "$CLUSTER_TYPE" == "kind" ]]; then
  "${dir}/smoke-test.sh" "http://localhost:${INGRESS_HOST_PORT}"
else
  warn "Run scripts/smoke-test.sh http://<node-ip>:30080 to test from your machine."
fi
ok "Done. Try: scripts/canary.sh 10 && scripts/verify-split.sh 200"
