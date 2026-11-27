#!/usr/bin/env bash
# Create (or connect to) the Kubernetes cluster.
#   CLUSTER_TYPE=kind      local cluster in Docker (Windows/WSL2, macOS, Linux)   [default]
#   CLUSTER_TYPE=k3s       single-node k3s on a Linux machine or free cloud VM
#   CLUSTER_TYPE=existing  use whatever cluster kubectl already points at
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"

case "$CLUSTER_TYPE" in
  kind)
    require docker kind kubectl
    if kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
      ok "kind cluster '$CLUSTER_NAME' already exists"
    else
      mkdir -p "$BUILD_DIR"
      sed -e "s|__NODE_IMAGE__|${KIND_NODE_IMAGE}|" \
          -e "s|__HOST_PORT__|${INGRESS_HOST_PORT}|" \
          -e "s|__CLUSTER_NAME__|${CLUSTER_NAME}|" \
          "${REPO_ROOT}/platform/kind/kind-config.yaml" > "${BUILD_DIR}/kind-config.yaml"
      log "Creating kind cluster '$CLUSTER_NAME' (about 1-2 minutes)"
      kind create cluster --config "${BUILD_DIR}/kind-config.yaml" --wait 120s
    fi
    kubectl config use-context "kind-${CLUSTER_NAME}" >/dev/null
    # kind has no metrics-server; the HorizontalPodAutoscalers need it.
    if ! kubectl -n kube-system get deploy metrics-server >/dev/null 2>&1; then
      log "Installing metrics-server (platform/metrics-server)"
      kubectl apply -k "${REPO_ROOT}/platform/metrics-server"
    fi
    kubectl -n kube-system rollout status deploy/metrics-server --timeout=180s
    ;;
  k3s)
    if ! command -v k3s >/dev/null 2>&1; then
      require curl sudo
      log "Installing k3s ${K3S_VERSION} (Traefik disabled so Istio's gateway can own the ingress)"
      # Pinned version: the installer's default "stable" channel moves over time and
      # could install a Kubernetes release that the pinned Istio does not support yet.
      curl -sfL https://get.k3s.io \
        | INSTALL_K3S_VERSION="${K3S_VERSION}" INSTALL_K3S_EXEC="--disable=traefik --write-kubeconfig-mode=644" sh -
    else
      ok "k3s is already installed"
    fi
    export KUBECONFIG="${KUBECONFIG:-/etc/rancher/k3s/k3s.yaml}"
    require kubectl
    kubectl wait --for=condition=Ready node --all --timeout=180s
    log "k3s ships metrics-server; checking it"
    kubectl -n kube-system rollout status deploy/metrics-server --timeout=180s
    warn "Use 'export KUBECONFIG=${KUBECONFIG}' in your shell before running kubectl yourself."
    ;;
  existing)
    require kubectl
    kubectl cluster-info >/dev/null || die "kubectl cannot reach a cluster"
    ok "Using current context: $(kubectl config current-context)"
    ;;
  *)
    die "Unknown CLUSTER_TYPE '$CLUSTER_TYPE' (use kind, k3s or existing)"
    ;;
esac

kubectl get nodes -o wide
ok "Cluster is ready"
