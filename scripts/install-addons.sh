#!/usr/bin/env bash
# Install the observability stack that ships with the Istio release:
# Prometheus (metrics), Grafana (dashboards), Jaeger (traces), Kiali (service graph).
# These are the free replacements for CloudWatch, CloudWatch dashboards and X-Ray.
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require kubectl

addons="$(istio_dir)/samples/addons"
[[ -d "$addons" ]] || die "Istio ${ISTIO_VERSION} not downloaded. Run scripts/install-istio.sh first."

for addon in prometheus grafana jaeger kiali; do
  log "Applying ${addon}"
  kubectl apply -f "${addons}/${addon}.yaml"
done

for deploy in prometheus grafana jaeger kiali; do
  kubectl -n istio-system rollout status "deploy/${deploy}" --timeout=300s
done
ok "Observability addons are running. Open one with: scripts/dashboards.sh kiali"
