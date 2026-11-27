#!/usr/bin/env bash
# Open an observability UI through a local port-forward (nothing is exposed publicly).
#   scripts/dashboards.sh kiali|grafana|jaeger|prometheus
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require kubectl

name="${1:-kiali}"
case "$name" in
  kiali|grafana|jaeger|prometheus) ;;
  *) die "Usage: scripts/dashboards.sh kiali|grafana|jaeger|prometheus" ;;
esac

if ISTIOCTL="$(istioctl_bin)"; then
  exec "$ISTIOCTL" dashboard "$name"
fi

# Fallback when istioctl is not available: plain port-forward.
case "$name" in
  kiali) svc="kiali"; port=20001 ;;
  grafana) svc="grafana"; port=3000 ;;
  jaeger) svc="tracing"; port=80 ;;
  prometheus) svc="prometheus"; port=9090 ;;
esac
log "Open http://localhost:${port}  (Ctrl+C to stop)"
kubectl -n istio-system port-forward "svc/${svc}" "${port}:${port}"
