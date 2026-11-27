#!/usr/bin/env bash
# Shared helpers for every script in scripts/. Source it, do not run it.
# shellcheck disable=SC2034  # variables here are used by the scripts that source this file

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# Load user settings from .env (copy .env.example to .env to change them).
if [[ -f "${REPO_ROOT}/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${REPO_ROOT}/.env"
  set +a
fi

# Defaults (each can be overridden in .env or on the command line).
CLUSTER_TYPE="${CLUSTER_TYPE:-kind}"            # kind | k3s | existing
CLUSTER_NAME="${CLUSTER_NAME:-mesh-demo}"
NAMESPACE="mesh-demo"                           # fixed: AuthorizationPolicies reference it
IMAGE_PREFIX="${IMAGE_PREFIX:-mesh-demo}"
IMAGE_TAG="${IMAGE_TAG:-1.0.0}"
PYTHON_IMAGE="${PYTHON_IMAGE:-python:3.12-slim}"
ISTIO_VERSION="${ISTIO_VERSION:-1.31.4}"
ISTIO_PROFILE="${ISTIO_PROFILE:-default}"       # default | ambient
KIND_NODE_IMAGE="${KIND_NODE_IMAGE:-kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5}"
INGRESS_HOST_PORT="${INGRESS_HOST_PORT:-8080}"
# k3s release for CLUSTER_TYPE=k3s (the version tested in this project; Istio 1.31 supports Kubernetes 1.32-1.37)
K3S_VERSION="${K3S_VERSION:-v1.36.6+k3s1}"
TOOLS_DIR="${REPO_ROOT}/.tools"
BUILD_DIR="${REPO_ROOT}/.build"
SERVICES=(frontend backend database)

if [[ -t 1 ]]; then
  C_BLUE=$'\033[0;34m'; C_GREEN=$'\033[0;32m'; C_YELLOW=$'\033[1;33m'; C_RED=$'\033[0;31m'; C_OFF=$'\033[0m'
else
  C_BLUE=""; C_GREEN=""; C_YELLOW=""; C_RED=""; C_OFF=""
fi

log()  { printf '%s[INFO]%s %s\n' "$C_BLUE" "$C_OFF" "$*"; }
ok()   { printf '%s[ OK ]%s %s\n' "$C_GREEN" "$C_OFF" "$*"; }
warn() { printf '%s[WARN]%s %s\n' "$C_YELLOW" "$C_OFF" "$*" >&2; }
die()  { printf '%s[FAIL]%s %s\n' "$C_RED" "$C_OFF" "$*" >&2; exit 1; }

require() {
  local missing=()
  for tool in "$@"; do
    command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
  done
  if ((${#missing[@]} > 0)); then
    die "Missing required tools: ${missing[*]}. See README.md > Prerequisites."
  fi
}

image_ref() {  # image_ref frontend -> mesh-demo/frontend:1.0.0
  printf '%s/%s:%s' "$IMAGE_PREFIX" "$1" "$IMAGE_TAG"
}

# Prefer an istioctl downloaded by install-istio.sh, then one on PATH.
istioctl_bin() {
  local local_bin="${TOOLS_DIR}/istio-${ISTIO_VERSION}/bin/istioctl"
  if [[ -x "$local_bin" ]]; then
    printf '%s' "$local_bin"
  elif command -v istioctl >/dev/null 2>&1; then
    command -v istioctl
  else
    return 1
  fi
}

istio_dir() {
  printf '%s' "${TOOLS_DIR}/istio-${ISTIO_VERSION}"
}

wait_rollouts() {  # wait_rollouts <namespace> <timeout>
  local ns="$1" timeout="${2:-300s}"
  local workloads
  workloads="$(kubectl -n "$ns" get deploy,statefulset -o name)"
  for w in $workloads; do
    if [[ "$(kubectl -n "$ns" get "$w" -o jsonpath='{.spec.replicas}')" == "0" ]]; then
      continue
    fi
    kubectl -n "$ns" rollout status "$w" --timeout="$timeout"
  done
}
