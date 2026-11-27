#!/usr/bin/env bash
# Deploy the application.
#   MESH=istio  (default) inside the Istio mesh, with gateway, canary routing and security
#   MESH=none   plain Kubernetes, no mesh (any cluster; also the benchmark baseline)
# Image names come from IMAGE_PREFIX / IMAGE_TAG in .env.
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require kubectl

MESH="${MESH:-istio}"
case "$MESH" in
  istio)
    overlay="istio"
    kubectl -n istio-system get deploy istiod >/dev/null 2>&1 \
      || die "Istio is not installed. Run scripts/install-istio.sh first (or use MESH=none)."
    ;;
  none) overlay="plain" ;;
  *) die "MESH must be 'istio' or 'none'" ;;
esac

# A throw-away kustomization that points at the chosen overlay and swaps in
# the configured image names. Kustomize needs relative paths, so it lives in the repo.
out="${BUILD_DIR}/deploy-${overlay}"
mkdir -p "$out"
{
  echo "apiVersion: kustomize.config.k8s.io/v1beta1"
  echo "kind: Kustomization"
  echo "resources:"
  echo "  - ../../k8s/overlays/${overlay}"
  echo "images:"
  for svc in "${SERVICES[@]}"; do
    echo "  - name: mesh-demo/${svc}"
    echo "    newName: ${IMAGE_PREFIX}/${svc}"
    echo "    newTag: \"${IMAGE_TAG}\""
  done
} > "${out}/kustomization.yaml"

log "Applying k8s/overlays/${overlay} to namespace ${NAMESPACE}"
kubectl apply -k "$out"
log "Waiting for the workloads to become ready"
wait_rollouts "$NAMESPACE" 300s

if [[ "$MESH" == "istio" ]]; then
  # Istio may inject the sidecar as a native sidecar (an init container), so both lists are checked.
  no_sidecar="$(kubectl -n "$NAMESPACE" get pods -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.containers[*].name}{" "}{.spec.initContainers[*].name}{"\n"}{end}' | grep -v istio-proxy || true)"
  if [[ -n "$no_sidecar" ]]; then
    warn "These pods have no Envoy sidecar (were they created before Istio was installed?):"
    printf '%s\n' "$no_sidecar" >&2
    warn "Fix with: kubectl -n ${NAMESPACE} rollout restart deploy,statefulset"
  else
    ok "Every pod has an Envoy sidecar (istio-proxy container)"
  fi
  case "$CLUSTER_TYPE" in
    kind) url="http://localhost:${INGRESS_HOST_PORT}" ;;
    *)    url="http://<node-ip>:30080   (node IPs: $(kubectl get nodes -o jsonpath='{.items[*].status.addresses[?(@.type=="InternalIP")].address}'))" ;;
  esac
  ok "App is deployed. Open ${url}"
else
  ok "App is deployed without a mesh. Open it with:"
  echo "    kubectl -n ${NAMESPACE} port-forward svc/frontend 8080:8080   # then http://localhost:8080"
fi
kubectl -n "$NAMESPACE" get pods -o wide
