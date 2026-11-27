#!/usr/bin/env bash
# Download istioctl (pinned version) and install Istio into the cluster.
#   ISTIO_PROFILE=default  sidecar mode (used by the demo)              [default]
#   ISTIO_PROFILE=ambient  adds ztunnel + istio-cni; sidecars still work (used by bench/)
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require kubectl curl tar

download_istio() {
  local dir os arch file url
  dir="$(istio_dir)"
  if [[ -x "${dir}/bin/istioctl" ]]; then
    return 0
  fi
  case "$(uname -s)" in
    Linux) os="linux" ;;
    Darwin) os="osx" ;;
    *) die "Unsupported OS $(uname -s). On Windows, run the scripts inside WSL2." ;;
  esac
  case "$(uname -m)" in
    x86_64|amd64) arch="amd64" ;;
    arm64|aarch64) arch="arm64" ;;
    *) die "Unsupported CPU architecture $(uname -m)" ;;
  esac
  if [[ "$os" == "osx" && "$arch" == "amd64" ]]; then
    file="istio-${ISTIO_VERSION}-osx.tar.gz"
  else
    file="istio-${ISTIO_VERSION}-${os}-${arch}.tar.gz"
  fi
  url="https://github.com/istio/istio/releases/download/${ISTIO_VERSION}/${file}"
  mkdir -p "$TOOLS_DIR"
  log "Downloading ${url}"
  curl -fsSL "$url" -o "${TOOLS_DIR}/${file}"
  tar -xzf "${TOOLS_DIR}/${file}" -C "$TOOLS_DIR"
  rm -f "${TOOLS_DIR}/${file}"
  ok "istioctl ${ISTIO_VERSION} is in ${dir}/bin"
}

download_istio
ISTIOCTL="$(istioctl_bin)"

args=(install -y -f "${REPO_ROOT}/istio/install/istio-config.yaml")
if [[ "$ISTIO_PROFILE" == "ambient" ]]; then
  args+=(--set profile=ambient)
elif [[ "$ISTIO_PROFILE" != "default" ]]; then
  die "ISTIO_PROFILE must be 'default' or 'ambient'"
fi
if [[ "$CLUSTER_TYPE" == "k3s" ]]; then
  # k3s keeps its CNI files in non-standard paths.
  args+=(--set values.global.platform=k3s)
fi

log "Checking the cluster meets Istio's requirements"
"$ISTIOCTL" x precheck

log "Installing Istio ${ISTIO_VERSION} (profile: ${ISTIO_PROFILE})"
"$ISTIOCTL" "${args[@]}"
kubectl -n istio-system rollout status deploy/istiod --timeout=300s
kubectl -n istio-system rollout status deploy/istio-ingressgateway --timeout=300s

log "Applying mesh-wide telemetry (tracing to Jaeger, Envoy access logs)"
kubectl apply -f "${REPO_ROOT}/istio/mesh/telemetry.yaml"
ok "Istio is installed. Next: scripts/install-addons.sh and scripts/deploy.sh"
