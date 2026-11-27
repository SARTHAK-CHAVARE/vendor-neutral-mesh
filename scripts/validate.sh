#!/usr/bin/env bash
# Every check that does not need a cluster: lint, unit + integration tests,
# Dockerfile lint, Kubernetes schema validation, Istio config analysis.
# Tools that are not installed are skipped with a warning (CI installs all of them).
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
cd "$REPO_ROOT"

failures=0 skipped=0
step() {  # step <name> <command...>
  local name="$1"
  shift
  log "$name"
  if "$@"; then ok "$name"; else warn "FAILED: $name"; failures=$((failures + 1)); fi
}
skip() { warn "SKIPPED: $1 ($2 not installed)"; skipped=$((skipped + 1)); }

PY="python3"
[[ -x .venv/bin/python ]] && PY=".venv/bin/python"

if "$PY" -m ruff --version >/dev/null 2>&1; then
  step "ruff lint" "$PY" -m ruff check .
  step "ruff format check" "$PY" -m ruff format --check .
else
  skip "ruff" "ruff"
fi

if "$PY" -m pytest --version >/dev/null 2>&1; then
  step "pytest (unit + integration)" "$PY" -m pytest
else
  skip "pytest" "pytest"
fi

if command -v shellcheck >/dev/null; then
  step "shellcheck" shellcheck scripts/*.sh scripts/lib/common.sh bench/run-benchmark.sh
else
  skip "shellcheck" "shellcheck"
fi

if command -v actionlint >/dev/null; then
  step "actionlint (CI workflow)" actionlint .github/workflows/ci.yml
else
  skip "actionlint" "actionlint"
fi

step "docs: links, anchors and Mermaid diagrams" scripts/check-docs.sh

if command -v hadolint >/dev/null; then
  step "hadolint" hadolint services/frontend/Dockerfile services/backend/Dockerfile services/database/Dockerfile
else
  skip "hadolint" "hadolint"
fi

mkdir -p "${BUILD_DIR}/rendered"
if command -v kubectl >/dev/null; then
  for overlay in plain istio; do
    step "render k8s/overlays/${overlay}" \
      bash -c "kubectl kustomize k8s/overlays/${overlay} > '${BUILD_DIR}/rendered/${overlay}.yaml'"
  done
else
  skip "kustomize render" "kubectl"
fi

if command -v kubeconform >/dev/null && [[ -s "${BUILD_DIR}/rendered/istio.yaml" ]]; then
  step "kubeconform (Kubernetes + Istio CRD schemas)" kubeconform -strict -summary \
    -kubernetes-version master \
    -schema-location default \
    -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' \
    "${BUILD_DIR}/rendered/plain.yaml" "${BUILD_DIR}/rendered/istio.yaml" \
    istio/mesh/telemetry.yaml istio/experiments/backend-fault-injection.yaml
else
  skip "kubeconform" "kubeconform"
fi

if ISTIOCTL="$(istioctl_bin)"; then
  if [[ -s "${BUILD_DIR}/rendered/istio.yaml" ]]; then
    step "istioctl analyze (offline)" "$ISTIOCTL" analyze --use-kube=false --all-namespaces \
      "${BUILD_DIR}/rendered/istio.yaml" istio/mesh/telemetry.yaml
  fi
  for profile in default ambient; do
    step "istioctl manifest generate (profile ${profile})" \
      bash -c "'$ISTIOCTL' manifest generate -f istio/install/istio-config.yaml --set profile=${profile} > /dev/null"
  done
else
  skip "istioctl checks" "istioctl"
fi

echo
if ((failures > 0)); then
  die "${failures} check(s) failed, ${skipped} skipped"
fi
ok "All checks passed (${skipped} skipped)"
